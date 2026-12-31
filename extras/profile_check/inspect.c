/* Command-line verifier for macOS. Use a specific, trusted reference as argv[1]. */
#include <stdio.h>
#include <stdlib.h>
#include "profile.h"
static Layout inspect(const char *file,Values *v) {
    unsigned char buf[4097];
    FILE *f=fopen(file,"rb");
    if (!f) return BAD_LAYOUT;
    size_t n=fread(buf,1,sizeof(buf),f);
    if (ferror(f)) n=0;
    fclose(f);
    return check_profile(buf,n,v);
}
int main(int argc,char **argv) {
    if(argc<3) {fprintf(stderr,"usage: inspect baseline.txt candidate.txt ...\n");return 2;}
    Values baseline;
    if(inspect(argv[1],&baseline)<SETUP || baseline.over_limit) {
        fprintf(stderr,"Unrecognized or out-of-range reference.\n");return 2;
    }
    int failures=0;
    for(int n=2;n<argc;n++) {
        Values v;
        Layout l=inspect(argv[n],&v);
        int valid=l==SETUP && !v.over_limit;
        for(int i=0;i<52;i++)
            if(abs(v.v[i]-baseline.v[i])>(i<10?250:0)) valid=0;
        printf("%s\t%s\t%s\n",valid?"MATCH":"REVIEW",l==SETUP?"Set-up":l==APPLIED?"Applied voltages":"unknown",argv[n]);
        if(!valid) failures=1;
    }
    return failures;
}
