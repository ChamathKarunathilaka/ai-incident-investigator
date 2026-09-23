package com.aiincidentinvestigator.simulation.inventory.web;

import java.time.Instant;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.context.request.WebRequest;
import org.springframework.web.servlet.mvc.method.annotation.ResponseEntityExceptionHandler;

@RestControllerAdvice
public class ApiExceptionHandler extends ResponseEntityExceptionHandler {
    private static final Logger log = LoggerFactory.getLogger(ApiExceptionHandler.class);

    public record ErrorResponse(Instant timestamp, String code, String message, String correlationId) {}

    @ExceptionHandler(ApiException.class)
    public ResponseEntity<Object> business(ApiException exception) {
        log.atWarn().addKeyValue("operation", "REQUEST_REJECTED")
                .addKeyValue("errorCode", exception.code()).log(exception.getMessage());
        return error(exception.status(), new HttpHeaders(), exception.code(), exception.getMessage());
    }

    @Override
    protected ResponseEntity<Object> handleExceptionInternal(Exception exception, Object body,
            HttpHeaders headers, HttpStatusCode status, WebRequest request) {
        log.atWarn().addKeyValue("operation", "INVALID_REQUEST")
                .addKeyValue("errorType", exception.getClass().getSimpleName())
                .addKeyValue("status", status.value()).log("Request could not be accepted");
        return error(status, headers, "INVALID_REQUEST",
                "Request could not be accepted; check the URL, method, content type and fields");
    }

    @ExceptionHandler(Exception.class)
    public ResponseEntity<Object> unexpected(Exception exception) {
        log.atError().addKeyValue("operation", "UNEXPECTED_ERROR")
                .setCause(exception).log("Unexpected request failure");
        return error(HttpStatusCode.valueOf(500), new HttpHeaders(),
                "INTERNAL_ERROR", "An unexpected error occurred");
    }

    private ResponseEntity<Object> error(HttpStatusCode status, HttpHeaders headers,
                                          String code, String message) {
        return new ResponseEntity<>(new ErrorResponse(Instant.now(), code, message,
                MDC.get("correlationId")), headers, status);
    }
}
