void usleep_scaled(unsigned long us);
#define usleep usleep_scaled
#define sleep(s) usleep_scaled((s) * 1000000UL)
