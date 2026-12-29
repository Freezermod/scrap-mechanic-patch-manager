// POSIX implementations of only the Win32 calls used by parallel_rows.h.
// An event is auto-reset and remembers one signal, including a signal
// delivered before the helper has returned to WaitForSingleObject.
typedef void *HANDLE;
typedef uint64_t DWORD_PTR;
typedef uint32_t DWORD;
typedef int32_t LONG;
typedef int BOOL;
#define WINAPI
#define ARRAYSIZE(a) (sizeof(a) / sizeof((a)[0]))
enum { TRUE = 1, FALSE = 0, WAIT_OBJECT_0 = 0, INFINITE = -1 };

static DWORD_PTR affinity;
static DWORD tick = 1000;
static DWORD GetTickCount(void) { return tick; }
static HANDLE GetCurrentProcess(void) { return NULL; }
static int GetProcessAffinityMask(HANDLE process, DWORD_PTR *visible, DWORD_PTR *all)
{
    assert(!process);
    *visible = affinity;
    *all = UINT64_MAX;
    return affinity != 0;
}

static LONG InterlockedCompareExchange(volatile LONG *p, LONG value, LONG expected)
{
    __atomic_compare_exchange_n(p, &expected, value, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST);
    return expected;
}

static LONG InterlockedExchange(volatile LONG *p, LONG value)
{
    return __atomic_exchange_n(p, value, __ATOMIC_SEQ_CST);
}

static LONG InterlockedIncrement(volatile LONG *p) { return __atomic_add_fetch(p, 1, __ATOMIC_SEQ_CST); }
static LONG InterlockedDecrement(volatile LONG *p) { return __atomic_sub_fetch(p, 1, __ATOMIC_SEQ_CST); }

typedef struct {
    pthread_mutex_t lock;
    pthread_cond_t cond;
    int pending, stopped;
} Event;

static pthread_t threads[WAVE_LANES - 1];
static atomic_uint created;
static int thread_handle;
// Inject failures only in single-owner tests.
static int fail_event, fail_thread, fail_signal;

static HANDLE CreateEventW(void *attr, int manual, int initial, void *name)
{
    assert(!attr && !manual && !initial && !name);
    if (fail_event && --fail_event == 0) return NULL;
    Event *e = calloc(1, sizeof *e);
    assert(e);
    assert(!pthread_mutex_init(&e->lock, NULL));
    assert(!pthread_cond_init(&e->cond, NULL));
    return e;
}

static int WaitForSingleObject(Event *e, int timeout)
{
    assert(timeout == INFINITE);
    assert(!pthread_mutex_lock(&e->lock));
    while (!e->pending && !e->stopped) assert(!pthread_cond_wait(&e->cond, &e->lock));
    e->pending = 0;
    int stopped = e->stopped;
    assert(!pthread_mutex_unlock(&e->lock));
    return stopped;
}

static int SetEvent(Event *e)
{
    if (fail_signal && --fail_signal == 0) return 0;
    assert(!pthread_mutex_lock(&e->lock));
    e->pending = 1;
    assert(!pthread_cond_signal(&e->cond));
    assert(!pthread_mutex_unlock(&e->lock));
    return 1;
}

static void CloseHandle(HANDLE handle)
{
    if (handle == &thread_handle) return; // retain pthread_t for test teardown
    Event *e = handle;
    assert(!pthread_cond_destroy(&e->cond));
    assert(!pthread_mutex_destroy(&e->lock));
    free(e);
}

static DWORD run_worker(void *arg);

static void *helper(void *arg)
{
    assert(run_worker(arg) == 0);
    return NULL;
}

static HANDLE CreateThread(void *attr, size_t stack, DWORD (*fn)(void *),
                           void *arg, int flags, void *tid)
{
    assert(!attr && !stack && fn == run_worker && !flags && !tid);
    if (fail_thread && --fail_thread == 0) return NULL;
    unsigned n = atomic_fetch_add(&created, 1);
    assert(n < ARRAYSIZE(threads));
    assert(!pthread_create(&threads[n], NULL, helper, arg));
    return &thread_handle;
}
