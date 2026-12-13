#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <time.h>
#include <sched.h>
#include <assert.h>
typedef uint64_t (*fn_t)(uint64_t);
static volatile uint64_t sink;
static fn_t load(const char *path) {
    FILE *f=fopen(path,"rb"); assert(f); unsigned char *p=mmap(NULL,4096,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0); assert(p!=MAP_FAILED);
    size_t n=fread(p,1,4096,f); assert(n>0 && n<4096 && feof(f)); fclose(f); assert(mprotect(p,4096,PROT_READ|PROT_EXEC)==0); return (fn_t)p;
}
static uint64_t ns(clockid_t id){struct timespec t; assert(clock_gettime(id,&t)==0); return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
__attribute__((noinline,noclone)) static uint64_t independent(fn_t f, unsigned n){
    uint64_t sum=0,x=0x123456789abcdef0ULL;
    for(unsigned i=0;i<n;i++){ x=x*6364136223846793005ULL+1; sum+=f(x); } return sum;
}
__attribute__((noinline,noclone)) static uint64_t dependent(fn_t f, unsigned n){
    uint64_t x=0, v=0x123456789abcdef0ULL;
    for(unsigned i=0;i<n;i++){ v=v*6364136223846793005ULL+1; x=f(x^v); } return x;
}
int main(int argc,char **argv){
    assert(argc==7); int cpu=atoi(argv[1]),reverse=atoi(argv[2]); cpu_set_t set; CPU_ZERO(&set); CPU_SET(cpu,&set); assert(sched_setaffinity(0,sizeof(set),&set)==0);
    fn_t f[4]; for(int i=0;i<4;i++){int j=reverse?3-i:i; f[j]=load(argv[3+j]);}
    const unsigned n=3000000; uint64_t (*modes[2])(fn_t,unsigned)={independent,dependent};
    for(int m=0;m<2;m++)for(int feat=0;feat<2;feat++){
        int a=feat*2,b=a+1; uint64_t ref=modes[m](f[a],n); assert(ref==modes[m](f[b],n));
        for(int pair=0;pair<32;pair++){
            for(int side=0;side<2;side++){
                int j=((pair+side+reverse)&1)?b:a; sink=modes[m](f[j],100000);
                struct rusage r1,r2; getrusage(RUSAGE_THREAD,&r1); uint64_t w0=ns(CLOCK_MONOTONIC_RAW),c0=ns(CLOCK_THREAD_CPUTIME_ID);
                uint64_t out=modes[m](f[j],n); uint64_t c1=ns(CLOCK_THREAD_CPUTIME_ID),w1=ns(CLOCK_MONOTONIC_RAW); getrusage(RUSAGE_THREAD,&r2); sink=out; assert(out==ref);
                printf("%d,%d,%d,%d,%d,%u,%llu,%llu,%ld,%ld,%llu\n",reverse,m,feat,pair,j%2,n,(unsigned long long)(c1-c0),(unsigned long long)(w1-w0),r2.ru_nivcsw-r1.ru_nivcsw,r2.ru_nvcsw-r1.ru_nvcsw,(unsigned long long)out);
            }
        }
    }
}
