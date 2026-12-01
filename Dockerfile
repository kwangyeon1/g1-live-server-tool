# syntax=docker/dockerfile:1
FROM eclipse-temurin:11-jdk AS builder
ENV GRADLE_USER_HOME=/home/build/.gradle HOME=/home/build
WORKDIR /work
RUN mkdir -p /home/build && chown 10001:10001 /work /home/build
COPY --chown=10001:10001 . /work/
COPY --from=overrides --chown=10001:10001 / /work/
USER 10001:10001
RUN sh gradlew --no-daemon --console=plain clean bootJar

FROM scratch
COPY --from=builder /work/build/libs/*.jar /
