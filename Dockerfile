# Kode - Emu in Docker: docker compose up -d, then open http://localhost:8010/
FROM debian:12-slim
COPY . /src
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends ca-certificates curl \
 && /src/install.sh --no-service --listen 0.0.0.0 \
 && rm -rf /var/lib/apt/lists/* /opt/dot-sim/kode-emu/target/release/build /opt/dot-sim/kode-emu/target/release/deps \
    /opt/dot-sim/kode-emu/target/release/.fingerprint /opt/dot-sim/kode-emu/target/release/incremental /opt/dot-sim/cargo/registry
# bubblewrap does not run inside an unprivileged container; the container is the sandbox.
ENV DOTSIM_HOST=0.0.0.0 DOTSIM_PORT=8010 DOTSIM_ROOT=/opt/dot-sim DOTSIM_SANDBOX=off DOTSIM_MAX=1 \
    DOTSIM_IDLE_S=1800 DOTSIM_MAX_LIFE_S=0 DOTSIM_WIFI=on PYTHONUNBUFFERED=1
USER dotsim
EXPOSE 8010
CMD ["python3", "/opt/dot-sim/app/server/dotsim.py"]
