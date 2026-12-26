#include <stdint.h>
#include <stdio.h>
#include <inttypes.h>
#include <time.h>
static uint8_t oracle[65536];
int main(void) {
  for (unsigned i=0;i<65536;i++){ unsigned n=0;while(n<16 && !(i&(1u<<n))) ++n;oracle[i]=n; }
  uint64_t checksum=0;
  for(uint64_t i=0;i<(UINT64_C(1)<<32);++i){
    uint64_t r=i | ((uint64_t)(~(uint32_t)i)<<32), out;
    __asm__ volatile("orl $65536,%k0; bsfl %k0,%k1" : "+r"(r), "=r"(out) : : "cc");
    if(out!=oracle[(uint16_t)i]){fprintf(stderr,"mismatch at %" PRIu64 "\n",i);return 1;}
    checksum+=out;
  }
  printf("cases=4294967296 mismatches=0 checksum=%" PRIu64 "\n",checksum);
  return checksum != UINT64_C(4294901760);
}
