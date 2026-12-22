FROM rust:1.97-slim-bookworm AS build
WORKDIR /signer
COPY Cargo.toml Cargo.lock ./
COPY src ./src
RUN cargo build --release --locked

FROM debian:bookworm-slim
RUN useradd --uid 10001 --no-create-home signer \
    && install -d -o signer -g signer -m 700 /data \
    && install -d -o signer -g signer -m 755 /run/signer
COPY --from=build /signer/target/release/miko-signer /usr/local/bin/miko-signer
ENV SIGNER_DIR=/data SIGNER_SOCKET=/run/signer/miko.sock
USER signer
CMD ["miko-signer"]
