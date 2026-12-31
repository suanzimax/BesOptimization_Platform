#include "profile.h"
int parse_sid4(const unsigned char *buf,size_t n,int *target) {
    Values v;
    int layout=check_profile(buf,n,&v);
    if(layout<SETUP || v.over_limit) return 0;
    memcpy(target,v.v,sizeof v.v);
    return layout==SETUP ? 1 : 2;
}
