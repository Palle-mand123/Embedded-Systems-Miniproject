/* The FIR and IIR filter, one sample at a time, for all six channels.
 * Integer arithmetic, bit for bit the same as filters/fixed_point.py.
 * The state starts as if the first sample had always been there. */
#ifndef FILTERS_H
#define FILTERS_H
#include "filter_coefficients.h"

#define AXES 6
enum { RAW, FIR, IIR, FILTERS };

typedef struct {
    int kind;
    bool started;
    int pos;                                /* FIR: place of the newest sample */
    short x[AXES][FIR_TAPS];                /* FIR: the last samples */
    int s[AXES][IIR_SECTIONS][4];           /* IIR: x[n-1], x[n-2], y[n-1], y[n-2] of each section */
} filter_t;

static inline short saturate16(long long v)
{
    return v > 32767 ? 32767 : v < -32768 ? -32768 : (short)v;
}

static inline void filter_reset(filter_t *f, int kind)
{
    f->kind = kind;
    f->started = false;
    f->pos = 0;
}

static inline void filter_step(filter_t *f, const short in[AXES], short out[AXES])
{
    if (f->kind == FIR) {
        f->pos = f->pos == 0 ? FIR_TAPS - 1 : f->pos - 1;
        for (int c = 0; c < AXES; c++) {
            long long acc = 1 << (FIR_FRAC - 1);
            if (!f->started)
                for (int i = 0; i < FIR_TAPS; i++) f->x[c][i] = in[c];
            f->x[c][f->pos] = in[c];
            int p = f->pos;
            for (int i = 0; i < FIR_TAPS; i++) {
                acc += FIR_H[i] * f->x[c][p];
                if (++p == FIR_TAPS) p = 0;
            }
            out[c] = saturate16(acc >> FIR_FRAC);
        }
    } else if (f->kind == IIR) {
        for (int c = 0; c < AXES; c++) {
            int v = in[c] * (1 << IIR_STATE_FRAC);
            for (int k = 0; k < IIR_SECTIONS; k++) {
                const short *q = IIR_SOS[k];
                int *s = f->s[c][k];
                if (!f->started) s[0] = s[1] = s[2] = s[3] = v;
                long long acc = (long long)q[0] * v + (long long)q[1] * s[0] + (long long)q[2] * s[1]
                              - (long long)q[3] * s[2] - (long long)q[4] * s[3];
                s[1] = s[0];
                s[0] = v;
                v = (int)((acc + (1 << (IIR_FRAC - 1))) >> IIR_FRAC);
                s[3] = s[2];
                s[2] = v;
            }
            out[c] = saturate16(((long long)v + (1 << (IIR_STATE_FRAC - 1))) >> IIR_STATE_FRAC);
        }
    } else {
        for (int c = 0; c < AXES; c++) out[c] = in[c];
    }
    f->started = true;
}

#endif
