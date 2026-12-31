#include <stdio.h>
#include <assert.h>
#include <stdlib.h>
#include "profile.h"
static unsigned tests;
static void expect(const char *row,const char *tail, Layout layout, int over) {
    char buf[512];
    int n=snprintf(buf,sizeof(buf),"%s%s",row,tail);
    assert(n>0 && n<(int)sizeof(buf));
    Values v;
    assert(check_profile((unsigned char *)buf,(size_t)n,&v)==layout);
    if (layout>=SETUP) assert(over==v.over_limit);
    ++tests;
}
int main(void){
    char row[256]="0";
    const char *ok="\nSet-up\t06/18/2026 06:28:54 PM\n";
    for(int i=0;i<51;i++)strcat(row,"\t0");
    expect(row,ok,SETUP,0);
    expect(row,"\r\nApplied voltages\t1/2/2026 3:58:15 PM",APPLIED,0);
    expect(row,"\r\nApplied voltages\t1/2/2026 3:58:15 PM\n",BAD_LAYOUT,0);
    expect(row,"\nSet-up\t06/18/2026 06:28:54 PM",BAD_LAYOUT,0);
    expect(row,"\nSet-up\t06/18/2026 06:28:54 PM\n\n",BAD_TIME,0);
    expect(row,"\r\nSet-up\t06/18/2026 06:28:54 PM\r\n",BAD_LAYOUT,0);
    expect(row,"\nSET-UP\t06/18/2026 06:28:54 PM\n",BAD_LAYOUT,0);
    expect(row,"\nSet-up\t02/29/2026 06:28:54 PM\n",BAD_TIME,0);
    expect(row,"\nSet-up\t02/29/2024 12:28:54 AM\n",SETUP,0);
    expect(row,"\nSet-up\t06/18/2026 13:28:54 PM\n",BAD_TIME,0);
    expect(row,"\nSet-up\t06/18/2026 06:60:54 PM\n",BAD_TIME,0);
    expect(row,"\nSet-up\t06/18/2026 06:28:60 PM\n",BAD_TIME,0);
    expect(row,"\nSet-up\t06/18/2026 06:28:54\n",BAD_TIME,0);
    expect(row,"\nSet-up\t\n",BAD_TIME,0);
    expect(row,"",BAD_LAYOUT,0);
    expect(row+2,ok,BAD_COUNT,0);
    expect(row,"\t0\nSet-up\t06/18/2026 06:28:54 PM\n",BAD_COUNT,0);
    expect(row,"\t\nSet-up\t06/18/2026 06:28:54 PM\n",BAD_COUNT,0);
    char tmp[270];
    const char *invalid[]={"0.0","+1","01","-0"," 1","12 3","1,2","", "111111111111111"};
    for(unsigned i=0;i<sizeof(invalid)/sizeof(*invalid);i++){
        snprintf(tmp,sizeof(tmp),"%s%s",invalid[i],row+1);
        expect(tmp,ok,BAD_INTEGER,0);
    }
    snprintf(tmp,sizeof(tmp),"\xef\xbb\xbf%s",row);
    expect(tmp,ok,BAD_ENCODING,0);
    snprintf(tmp,sizeof(tmp),"-17000%s",row+1);expect(tmp,ok,SETUP,0);
    snprintf(tmp,sizeof(tmp),"17001%s",row+1);expect(tmp,ok,SETUP,1);
    Values v;
    unsigned char raw[4097]={0};
    assert(check_profile(raw,0,&v)==BAD_LAYOUT);
    assert(check_profile(raw,sizeof(raw),&v)==BAD_LAYOUT);
    assert(check_profile(raw,200,&v)==BAD_ENCODING);
    tests+=3;
    printf("%u edge cases passed\n",tests);
    return 0;
}
