#include <immintrin.h>
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef unsigned char __attribute__((ms_abi)) boxfn(const float*, const float*);
extern boxfn native, fast;
static uint32_t state=427;
static uint32_t next(void) {
    state ^= state << 13;
    state ^= state >> 17;
    return state ^= state << 5;
}
static float random_float(int raw) {
    uint32_t bits=next();
    if (!raw) return ((int)(bits%161)-80)*.0625f;
    if ((bits & 7)==0) {
        const uint32_t extreme[]={0,1,0x80000000u,0x7fc00000,0xff800000,0x7f800000,0x7f7fffff,0xff7fffff};
        bits=extreme[(bits>>3)%8];
    }
    float v;
    memcpy(&v,&bits,4);
    return v;
}
static uint64_t now(void) {
    struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;
}
enum { N=8192 };
static float b[N][6];
static const float planes[24]={1,0,0,1,-1,0,0,1,0,1,0,1,0,-1,0,1,0,0,1,1,0,0,-1,1};
int main(void){
    unsigned saved=_mm_getcsr();
    for(unsigned mode=0;mode<8;++mode){
        _mm_setcsr((saved&~0xe040)|((mode&1)?0x8040:0)|((mode>>1)<<13));
        for(unsigned plane=0;plane<6;++plane) {
            for(unsigned corner=0;corner<8;++corner) {
                float cube[6]={-1,-1,-1,1,1,1};
                float v[24]={0};
                for (unsigned axis=0;axis<3;++axis)
                    v[4*plane+axis]=(corner&(1<<axis))?1:-1;
                v[4*plane+3]=-3;
                assert(native(v,cube)==1 && fast(v,cube)==1);
                v[4*plane+3]=-3.001f;
                assert(native(v,cube)==0 && fast(v,cube)==0);
            }
        }
        for(unsigned i=0;i<50000;++i) {
            float v[30];
            for(int j=0;j<30;++j)v[j]=random_float(i&1);
            if ((i & 3)==3) {
                // A single difficult plane can be masked by a rejection on another plane.
                for (unsigned k=1;k<6;++k) memcpy(v+4*k,v,16);
            }
            assert(native(v,v+24)==fast(v,v+24));
        }
    }
    _mm_setcsr(saved);
    puts("400000 decisions matched with every rounding mode, both FTZ/DAZ settings.");
    for (int pattern=0;pattern<3;++pattern) {
        for(int i=0;i<N;++i) {
            for(int k=0;k<3;++k) {
                float center = pattern==0?random_float(0)/10:pattern==1?random_float(0)/3:-3;
                b[i][k]=center-.125f;
                b[i][k+3]=center+.125f;
            }
            assert(native(planes,b[i])==fast(planes,b[i]));
        }
        boxfn *fns[]={native,fast};
        for (int sample=0;sample<8;sample++) {
            int n=((sample+1)/2)%2;
            uint64_t start=now();
            unsigned count=0;
            for(int k=0;k<8;++k)
                for(int i=0;i<N;++i)
                    count+=fns[n](planes,b[i]);
            printf("%d %d %u %.2f\n",pattern,n,count/8,(now()-start)/(8.*N));
        }
    }
}
