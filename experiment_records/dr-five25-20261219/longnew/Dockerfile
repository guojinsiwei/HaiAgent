FROM delta-five-longcli:20261217-ready AS packages
COPY *.deb SHA256SUMS /debs/
RUN cd /debs && sha256sum -c SHA256SUMS && mkdir /runtime && \
    while read -r sha package; do dpkg-deb --extract "$package" /runtime || exit 1; done < SHA256SUMS

FROM delta-five-longcli:20261217-ready
COPY --from=packages /runtime/usr/ /usr/
COPY --from=packages /runtime/lib/ /usr/lib/
RUN ldconfig && qemu-system-riscv64 --version && riscv64-linux-gnu-gcc --version && \
    riscv64-linux-gnu-objdump -i | grep elf64-big && which bc
WORKDIR /app
