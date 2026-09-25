# Build stage: compiles the jar. Not present in the runtime image, so Maven,
# the JDK and the full dependency cache never ship in the final container.
FROM maven:3.9-eclipse-temurin-21 AS build
WORKDIR /build
COPY pom.xml .
RUN mvn -q -B dependency:go-offline
COPY src ./src
RUN mvn -q -B -DskipTests package

# Runtime stage: JRE only (no JDK/Maven), non-root user, single jar.
FROM eclipse-temurin:21-jre-alpine
RUN addgroup -S app && adduser -S app -G app
WORKDIR /app
COPY --from=build /build/target/backend-0.1.0-SNAPSHOT.jar app.jar
USER app
# Binding 0.0.0.0 is required in a container - the default 127.0.0.1 from
# application.properties would be unreachable from other containers/host.
ENV SERVER_ADDRESS=0.0.0.0 \
    SERVER_PORT=8081
EXPOSE 8081
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=6 \
    CMD wget -qO- http://localhost:8081/api/health >/dev/null || exit 1
ENTRYPOINT ["java", "-jar", "app.jar"]
