package com.sysops.ticketing.notification;

import com.sysops.ticketing.common.Notification;
import com.sysops.ticketing.common.NotificationRepository;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/** Read-only API over the notifications that were (stub) sent. */
@RestController
public class NotificationController {

    private final NotificationRepository notifications;

    public NotificationController(NotificationRepository notifications) {
        this.notifications = notifications;
    }

    @GetMapping("/notifications")
    public List<Notification> list(@RequestParam(name = "ticketKey", required = false) String ticketKey) {
        if (ticketKey != null && !ticketKey.isBlank()) {
            return notifications.findByTicketKeyOrderBySentAtAsc(ticketKey);
        }
        return notifications.findTop100ByOrderBySentAtDesc();
    }
}
