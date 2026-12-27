/* Testbench for both accelerators, for C simulation and C/RTL co-simulation.
 * cnn_tb.cpp and snn_tb.cpp define TOP, WORDS and MODEL and include this file.
 *
 * Every window must give exactly the scores and spike counts that the Python reference
 * calculated. The other cases are the errors the board could meet.
 */
#include <stdio.h>
#include <string.h>
#include "network_params.h"

static int mem[MEM_WORDS];          /* stands in for DDR */
static int result[RESULT_WORDS];
static int failed = 0;

static void check(bool ok, const char *what) {
    printf("  %s  %s\n", ok ? "ok  " : "FAIL", what);
    failed += !ok;
}

static int load_params(const int *block) {
    memset(mem, 0, sizeof mem);
    memcpy(mem, block, WORDS * sizeof(int));
    TOP(mem, CMD_LOAD_PARAMS, result);
    return result[0];
}

static int load_window(const short x[STEPS][CHANNELS]) {
    const short *p = &x[0][0];
    for (int i = 0; i < WINDOW_WORDS; i++)
        mem[i] = (int)((unsigned)(unsigned short)p[2 * i] | (unsigned)(unsigned short)p[2 * i + 1] << 16);
    TOP(mem, CMD_LOAD_WINDOW, result);
    return result[0];
}

static bool run_matches(const int expect[CLASSES + 3]) {
    TOP(mem, CMD_RUN, result);
    return result[0] == ST_OK && memcmp(result + 1, expect, (CLASSES + 3) * sizeof(int)) == 0;
}

int main(void) {
    static const int *const block[3] = {PARAMS_OF(RAW), PARAMS_OF(FIR), PARAMS_OF(IIR)};
    static const short (*const x[3])[STEPS][CHANNELS] = {TEST_X_RAW, TEST_X_FIR, TEST_X_IIR};
    static const int (*const expect[3])[CLASSES + 3] = {EXPECT_OF(RAW), EXPECT_OF(FIR), EXPECT_OF(IIR)};
    static const char *const name[3] = {"raw", "FIR", "IIR"};
    static int damaged[WORDS];
    char text[96];

    printf("%s, %s\n", MODEL, PARAMS_NOTE);
    TOP(mem, CMD_RUN, result);
    check(result[0] == ST_NO_PARAMS, "refuses to run before the weights are loaded");
    memcpy(damaged, block[0], sizeof damaged);
    damaged[100] ^= 1;
    check(load_params(damaged) == ST_BAD_PARAMS, "finds one wrong bit in the weights");
    TOP(mem, CMD_RUN, result);
    check(result[0] == ST_NO_PARAMS, "does not run with damaged weights");
    damaged[0] = 0;
    check(load_params(damaged) == ST_BAD_PARAMS, "refuses weights for another network");
    check(load_params(block[0]) == ST_OK, "loads correct weights");
    TOP(mem, CMD_RUN, result);
    check(result[0] == ST_NO_WINDOW, "refuses to run before a window is loaded");
    TOP(mem, 7, result);
    check(result[0] == ST_BAD_CMD, "refuses an unknown command");

    for (int f = 0; f < 3; f++) {
        int same = 0;
        check(load_params(block[f]) == ST_OK, "loads the next weights");
        for (int v = 0; v < TEST_WINDOWS; v++) same += load_window(x[f][v]) == ST_OK && run_matches(expect[f][v]);
        sprintf(text, "%s: %d of %d windows give exactly the reference scores", name[f], same, TEST_WINDOWS);
        check(same == TEST_WINDOWS, text);
    }
    check(run_matches(expect[2][TEST_WINDOWS - 1]), "the same window again gives the same scores");
    printf("%s\n", failed ? "FAILED" : "ALL TESTS PASSED");
    return failed != 0;
}
