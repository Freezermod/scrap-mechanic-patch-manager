// Structures touched by the verified 0.7.3.776 connected-body walk.
#ifndef LIFT_COMPONENT_H
#define LIFT_COMPONENT_H

#include <stdint.h>
#include <stddef.h>
#include <string.h>

typedef struct { unsigned char *body; int32_t *owner; } Shared;
typedef struct Node {
    struct Node *left, *parent, *right;
    unsigned char color, nil, pad[6];
    Shared item;
} Node;
typedef struct { Node *head; size_t count; } Tree;
typedef struct Link { struct Link *next, *previous; unsigned char *joint; } Link;

_Static_assert(offsetof(Node, nil) == 0x19 && offsetof(Node, item) == 0x20, "Unexpected tree layout");
_Static_assert(offsetof(Link, joint) == 0x10, "Unexpected joint layout");

static void *field(const unsigned char *item, size_t offset)
{
    void *value;
    memcpy(&value, item + offset, sizeof value);
    return value;
}

static Node *following(Node *node)
{
    if (!node->right->nil) {
        node = node->right;
        while (!node->left->nil) node = node->left;
    } else {
        while (!node->parent->nil && node == node->parent->right) node = node->parent;
        node = node->parent;
    }
    return node;
}

// The game inserts bodies ordered by pointer. Only inspect another body's
// list once the live native set confirms that it owns that body.
static int contains_body(const Tree *tree, const unsigned char *body)
{
    Node *node = tree->head->parent;
    while (!node->nil) {
        if (node->item.body == body) return 1;
        node = (uintptr_t)body < (uintptr_t)node->item.body ? node->left : node->right;
    }
    return 0;
}

// The stock walk follows the other end of each joint. For a connected set
// each root therefore sees the same shapes if every edge can be traversed
// in both directions. Reject edits in progress, incomplete endpoints, and
// unusually dense graphs. Every failure returns to the native loop.
static int reciprocal(const Tree *tree)
{
    if (tree->count < 8 || tree->count > 2048) return 0;
    size_t visits = 128 * tree->count, nodes = 0;
    for (Node *node = tree->head->left; !node->nil; node = following(node)) {
        unsigned char *body = node->item.body;
        if (++nodes > tree->count || !body || !node->item.owner) return 0;
        Link *head = field(body, 0x188);
        if (!head || head->next == head) return 0;
        for (Link *link = head->next; link != head; link = link->next) {
            if (!link || !visits-- || !link->joint) return 0;
            unsigned char *a = field(link->joint, 0x50), *b = field(link->joint, 0x60);
            if (!a || !b) return 0;
            unsigned char *left = field(a, 0x80), *right = field(b, 0x80);
            if (left == right || (left != body && right != body)) return 0;
            unsigned char *other = left == body ? right : left;
            if (!other || !contains_body(tree, other)) return 0;
            Link *peer = field(other, 0x188);
            if (!peer) return 0;
            Link *back = peer->next;
            while (back != peer) {
                if (!back || !visits--) return 0;
                if (back->joint == link->joint) break;
                back = back->next;
            }
            if (back == peer) return 0;
        }
    }
    return nodes == tree->count;
}

#endif
