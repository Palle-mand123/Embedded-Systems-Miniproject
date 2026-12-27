// Made by filters/design/design_filters.py, do not edit.
#ifndef FILTER_COEFFICIENTS_H
#define FILTER_COEFFICIENTS_H
#define FIR_TAPS 19
#define FIR_FRAC 15
#define IIR_SECTIONS 3
#define IIR_FRAC 14
#define IIR_STATE_FRAC 8
static const short FIR_H[FIR_TAPS] = {143, 65, -305, -908, -1210, -455, 1757, 4955, 7841, 9002, 7841, 4955, 1757, -455, -1210, -908, -305, 65, 143};
// b0, b1, b2, a1, a2 (a0 = 1)
static const short IIR_SOS[IIR_SECTIONS][5] = {
    {922, 1845, 922, -17531, 4836},
    {1018, 2037, 1018, -19359, 7048},
    {1243, 2485, 1243, -23627, 12214}};
#endif
