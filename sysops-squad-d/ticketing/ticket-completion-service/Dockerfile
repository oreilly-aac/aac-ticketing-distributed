# syntax=docker/dockerfile:1
# ticket-completion-service (Ticketing domain, Java). Build context is the ticketing/ directory:
#   docker build -f ticketing/ticket-completion-service/Dockerfile -t local/ticket-completion-service:latest ticketing
# Everything compiles inside the container; the host needs only Docker.

# ---- builder: Java 25 (LTS) JDK, Maven via the wrapper ------------------------------------
FROM eclipse-temurin:25-jdk AS builder
WORKDIR /build
COPY mvnw pom.xml ./
COPY .mvn .mvn
# The parent pom lists every module, so each sibling's pom.xml must be present for the
# reactor to resolve; only this service and the shared library are actually compiled.
COPY assignment-service/pom.xml assignment-service/pom.xml
COPY notification-service/pom.xml notification-service/pom.xml
COPY ticket-completion-service/pom.xml ticket-completion-service/pom.xml
COPY ticketing-common ticketing-common
COPY ticket-completion-service ticket-completion-service
# The BuildKit cache mount keeps the Maven distribution and dependencies between builds.
RUN --mount=type=cache,target=/root/.m2 \
    ./mvnw -q -B -pl ticket-completion-service -am -DskipTests package \
    && cp ticket-completion-service/target/ticket-completion-service-*.jar /build/app.jar

# ---- runtime: slim JRE only ----------------------------------------------------------------
FROM eclipse-temurin:25-jre-alpine
RUN addgroup -S sysops && adduser -S -G sysops sysops
WORKDIR /app
COPY --from=builder /build/app.jar /app/app.jar
USER sysops
EXPOSE 8080
ENV JAVA_TOOL_OPTIONS="-XX:MaxRAMPercentage=75.0 -XX:+UseSerialGC"
ENTRYPOINT ["java", "-jar", "/app/app.jar"]
