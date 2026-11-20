package com.aiincidentinvestigator.simulation.observer;

/** Permanent envelope/key validation failure, distinct from processing failures. */
public class InvalidEventException extends IllegalArgumentException {
    public InvalidEventException(String message) { super(message); }
}
