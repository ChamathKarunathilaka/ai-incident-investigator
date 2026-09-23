package com.aiincidentinvestigator.simulation.order;

public class DownstreamFailure extends RuntimeException {
    public enum Kind { REJECTED, TIMEOUT, UNAVAILABLE }
    private final Kind kind;
    private final int downstreamStatus;

    public DownstreamFailure(Kind kind, int downstreamStatus, Throwable cause) {
        super("Downstream operation failed", cause);
        this.kind = kind;
        this.downstreamStatus = downstreamStatus;
    }

    public Kind kind() { return kind; }
    public int downstreamStatus() { return downstreamStatus; }
}
