/* Offline, strict byte comparison with two observed SID4 text layouts.
   No conversions, locale handling or hardware commands. */
#ifndef SID4_PROFILE
#define SID4_PROFILE
#include <stddef.h>
#include <string.h>
typedef enum { BAD_ENCODING, BAD_COUNT, BAD_INTEGER, BAD_LAYOUT, BAD_TIME, SETUP, APPLIED } Layout;
typedef struct { int v[52], over_limit; } Values;
static int digits(const char **cursor, int minlen, int maxlen, char separator) {
    const char *p=*cursor;
    int n=0,val=0;
    while (n<maxlen && *p>='0' && *p<='9') { val=10*val+(*p++-'0'); ++n; }
    if (n<minlen || *p!=separator) return -1;
    *cursor=p+1;
    return val;
}
static int timestamp(const char *p,int padded) {
    int m=digits(&p,padded?2:1,2,'/');
    int d=digits(&p,padded?2:1,2,'/');
    int y=digits(&p,4,4,' ');
    int h=digits(&p,padded?2:1,2,':');
    int mi=digits(&p,2,2,':');
    int s=digits(&p,2,2,' ');
    if (y<1 || m<1 || m>12 || d<1 || h<1 || h>12 || mi<0 || mi>59 || s<0 || s>59)
        return 0;
    const int mdays[]={0,31,28,31,30,31,30,31,31,30,31,30,31};
    int leap=(y%4==0 && (y%100!=0 || y%400==0));
    return d<=mdays[m]+(m==2 && leap) && (!strcmp(p,"AM") || !strcmp(p,"PM"));
}
static Layout check_profile(const unsigned char *bytes,size_t len,Values *values) {
    /* One file at a time; the GUI thread is the only caller. */
    static char buf[4097];
    memset(values,0,sizeof(*values));
    if (!len || len>4096) return BAD_LAYOUT;
    for (size_t i=0;i<len;i++) {
        unsigned char b=bytes[i];
        if ((b<32 && b!='\t' && b!='\r' && b!='\n') || b>126) return BAD_ENCODING;
    }
    memcpy(buf,bytes,len); buf[len]=0;
    char *end=strchr(buf,'\n');
    if (!end || end==buf) return BAD_LAYOUT;
    int cr=end[-1]=='\r';
    char *second=end+1;
    end[-cr]='\0';
    char *p=buf;
    for (int i=0;i<52;i++) {
        int neg=(*p=='-');
        p+=neg;
        if (*p<'0' || *p>'9' || (*p=='0' && (neg || (p[1]>='0' && p[1]<='9')))) return BAD_INTEGER;
        int v=0;
        while (*p>='0' && *p<='9') {
            if (v>9999) return BAD_INTEGER;
            v=v*10+(*p++-'0');
        }
        if (*p && *p!='\t') return BAD_INTEGER;
        if (i<51 && !*p) return BAD_COUNT;
        if (i==51 && *p) return BAD_COUNT;
        if (v>17000) values->over_limit=1;
        values->v[i]=neg?-v:v;
        if (*p) ++p;
    }
    if (!cr && !strncmp(second,"Set-up\t",7) && buf[len-1]=='\n') {
        buf[len-1]=0;
        return timestamp(second+7,1)?SETUP:BAD_TIME;
    }
    if (cr && !strncmp(second,"Applied voltages\t",17) && buf[len-1]!='\n')
        return timestamp(second+17,0)?APPLIED:BAD_TIME;
    return BAD_LAYOUT;
}
#endif
