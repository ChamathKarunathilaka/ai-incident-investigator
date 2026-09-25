# Build stage: compiles the jar. Not present in the runtime image.
FROM maven:3.9-eclipse-temurin-21 AS build
WORKDIR /build
COPY pom.xml .
RUN mvn -q -B dependency:go-offline
COPY src ./src
RUN mvn -q -B -DskipTests package

# Runtime stage: JRE only, non-root user, single jar.
FROM eclipse-temurin:21-jre-alpine
RUN addgroup -S app && adduser -S app -G app
WORKDIR /app
COPY --from=build /build/target/inventory-service-0.1.0-SNAPSHOT.jar app.jar
USER app
ENV SERVER_ADDRESS=0.0.0.0 \
    SERVER_PORT=8085
EXPOSE 8085
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=6 \
    CMD wget -qO- http://localhost:8085/actuator/health >/dev/null || exit 1
ENTRYPOINT ["java", "-jar", "app.jar"]
