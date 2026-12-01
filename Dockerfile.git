# syntax=docker/dockerfile:1
FROM eclipse-temurin:11-jdk AS builder
ENV GRADLE_USER_HOME=/home/build/.gradle HOME=/home/build
WORKDIR /work
RUN mkdir -p /home/build && chown 10001:10001 /work /home/build
ADD --chown=10001:10001 source.tar /work/
USER 10001:10001
RUN --mount=type=secret,id=appconfig,target=/work/src/main/resources/application.yml,uid=10001,required=true \
    --mount=type=secret,id=dbconfig,target=/work/src/main/java/org/yht/config/DatabaseConfig.java,uid=10001,required=true \
    sh gradlew --no-daemon --console=plain clean bootJar

FROM scratch
COPY --from=builder /work/build/libs/*.jar /
