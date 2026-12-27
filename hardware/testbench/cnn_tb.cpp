#define MODEL "CNN"
#define TOP cnn_top
#define WORDS CNN_WORDS
#define PARAMS_OF(filter) PARAMS_CNN_##filter
#define EXPECT_OF(filter) EXPECT_CNN_##filter
#include "nn_tb.h"
