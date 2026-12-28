/* Reads parameter blocks and windows from DDR. Used by both accelerators. */
#ifndef NN_LOAD_H
#define NN_LOAD_H
#include "nn.h"

template <int R, int C>
static void load_matrix(const int *src, int &pos, unsigned &sum, short w[R][C]) {
#pragma HLS INLINE off
    int p = pos;
    unsigned s = sum;
    for (int r = 0; r < R; r++)
        for (int c = 0; c < C; c++) {
#pragma HLS PIPELINE II=1
            int v = src[p++];
            s += (unsigned)v;
            w[r][c] = (short)v;
        }
    pos = p;
    sum = s;
}

template <int N, typename T>
static void load_vector(const int *src, int &pos, unsigned &sum, T b[N]) {
#pragma HLS INLINE off
    int p = pos;
    unsigned s = sum;
    for (int i = 0; i < N; i++) {
#pragma HLS PIPELINE II=1
        int v = src[p++];
        s += (unsigned)v;
        b[i] = (T)v;
    }
    pos = p;
    sum = s;
}

static int load_word(const int *src, int &pos, unsigned &sum) {
#pragma HLS INLINE
    int v = src[pos++];
    sum += (unsigned)v;
    return v;
}

static void load_window(const int *src, short x[STEPS][CHANNELS]) {
#pragma HLS INLINE off
    for (int t = 0; t < STEPS; t++)
        for (int c = 0; c < CHANNELS / 2; c++) {
#pragma HLS PIPELINE II=1
            int v = src[t * (CHANNELS / 2) + c];
            x[t][2 * c] = (short)(v & 0xFFFF);
            x[t][2 * c + 1] = (short)(v >> 16);
        }
}

#endif
