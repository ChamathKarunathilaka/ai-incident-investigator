package com.aiincidentinvestigator.incidents;

/** A permanent input-contract failure; retrying the same bytes cannot fix it. */
public class InvalidEventException extends IllegalArgumentException {
    public InvalidEventException(String message) { super(message); }
    public InvalidEventException(String message, Throwable cause) { super(message, cause); }
}
