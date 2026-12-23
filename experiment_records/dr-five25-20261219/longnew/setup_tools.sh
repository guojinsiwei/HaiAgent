#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
here=$(pwd -P)
test "$here" = /mnt/data3/surf3/dr-five25-20261219/longnew
img=sha256:c6cb46287d05e5ff18acaded2ec4710cb4df86287ed9e93d8681fc54cbe1612a
mkdir -p "$here/toolchain/runtime"
args=(--rm --read-only --network none --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges --tmpfs /tmp:rw,nosuid,nodev,size=512m,mode=1777)
docker run "${args[@]}" -v "$here/toolchain/debs:/debs:ro" -v "$here/toolchain/runtime:/runtime" -w /debs "$img" bash -ec '
sha256sum --check SHA256SUMS
while read -r sha package; do dpkg-deb --extract "$package" /runtime; done < SHA256SUMS
'
docker run "${args[@]}" -v "$here/toolchain/runtime:/opt/xv:ro" \
  -e PATH=/opt/xv/usr/bin:/usr/local/bin:/usr/bin:/bin \
  -e LD_LIBRARY_PATH=/opt/xv/usr/lib/x86_64-linux-gnu:/opt/xv/lib/x86_64-linux-gnu \
  -w /tmp "$img" bash -ec '
qemu-system-riscv64 --version
riscv64-linux-gnu-gcc --version
riscv64-linux-gnu-objdump -i | grep elf64-big
echo "int main(void){return 0;}" | riscv64-linux-gnu-gcc -nostdlib -ffreestanding -x c -c -o probe.o -
riscv64-linux-gnu-ld -e main -o probe.elf probe.o
timeout 2 qemu-system-riscv64 -machine virt -bios none -nographic -kernel probe.elf || test "$?" = 124
'
