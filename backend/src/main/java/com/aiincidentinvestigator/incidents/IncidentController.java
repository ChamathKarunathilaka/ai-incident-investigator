package com.aiincidentinvestigator.incidents;

import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/incidents")
public class IncidentController {
    private final IncidentStore store;
    public IncidentController(IncidentStore store) { this.store = store; }
    @GetMapping public List<Incident> list() { return store.list(); }
    @GetMapping("/active") public List<Incident> active() {
        return store.list().stream().filter(incident -> incident.status() == Incident.Status.OPEN).toList();
    }
    @GetMapping("/{id}") public Incident find(@PathVariable UUID id) {
        return store.find(id).orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Incident not found"));
    }
    @GetMapping("/{id}/evidence") public List<Incident.Evidence> evidence(@PathVariable UUID id) {
        return find(id).evidence();
    }
    @GetMapping("/{id}/history") public List<IncidentHistoryEntry> history(@PathVariable UUID id) {
        find(id);
        return store.history(id);
    }
}
