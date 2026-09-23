package com.aiincidentinvestigator.simulation.user;

import java.util.Comparator;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import com.aiincidentinvestigator.simulation.user.web.ApiException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

@Service
public class UserStore {
    private static final Logger log = LoggerFactory.getLogger(UserStore.class);
    private final ConcurrentHashMap<UUID, UserController.User> users = new ConcurrentHashMap<>();

    private final UserMetrics metrics;

    public UserStore(UserMetrics metrics) { this.metrics = metrics; }

    public UserController.User create(UserController.CreateUser request) {
        var user = new UserController.User(UUID.randomUUID(), request.name().strip(), request.email().strip());
        users.put(user.id(), user);
        metrics.created();
        log.atInfo().addKeyValue("operation", "CREATE_USER").addKeyValue("userId", user.id())
                .log("User created");
        return user;
    }

    public UserController.User get(UUID id) {
        var user = users.get(id);
        if (user == null) {
            log.atWarn().addKeyValue("operation", "LOOKUP_USER").addKeyValue("userId", id)
                    .log("User not found");
            throw new ApiException(HttpStatus.NOT_FOUND, "USER_NOT_FOUND", "User not found");
        }
        log.atInfo().addKeyValue("operation", "LOOKUP_USER").addKeyValue("userId", id).log("User found");
        return user;
    }

    public List<UserController.User> list() {
        var result = users.values().stream().sorted(Comparator.comparing(UserController.User::id)).toList();
        log.atInfo().addKeyValue("operation", "LIST_USERS").addKeyValue("count", result.size())
                .log("Users listed");
        return result;
    }
}
