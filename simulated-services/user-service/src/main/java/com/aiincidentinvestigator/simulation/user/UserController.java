package com.aiincidentinvestigator.simulation.user;

import java.net.URI;
import java.util.List;
import java.util.UUID;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/users")
public class UserController {
    private final UserStore store;

    public UserController(UserStore store) { this.store = store; }

    public record CreateUser(
            @NotBlank @Size(max = 100) String name,
            @NotBlank @Email @Size(max = 254) String email) {}

    public record User(UUID id, String name, String email) {}

    @GetMapping
    public List<User> list() { return store.list(); }

    @GetMapping("/{id}")
    public User get(@PathVariable UUID id) { return store.get(id); }

    @PostMapping
    public ResponseEntity<User> create(@Valid @RequestBody CreateUser request) {
        User user = store.create(request);
        return ResponseEntity.created(URI.create("/api/users/" + user.id())).body(user);
    }
}
