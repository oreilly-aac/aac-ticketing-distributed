package com.sysops.ticketing.notification;

import com.sysops.ticketing.common.ExpertAssignedMessage;
import com.sysops.ticketing.common.Notification;
import com.sysops.ticketing.common.NotificationRepository;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

/**
 * Stages 4 and 5 of the ticket lifecycle: email the customer that an expert was assigned,
 * then route the ticket to the expert's device. Both are logging stubs; the routing goes to a
 * fixed device address (Expert 1's) because there is no real fleet of handsets behind this demo.
 */
@Service
public class NotificationService {

    private final NotificationRepository notifications;
    private final EmailStub email;
    private final String expertDeviceAddress;

    public NotificationService(NotificationRepository notifications, EmailStub email,
                               @Value("${sysops.expert-device-address:wmrichards1@gmail.com}") String expertDeviceAddress) {
        this.notifications = notifications;
        this.email = email;
        this.expertDeviceAddress = expertDeviceAddress;
    }

    @Transactional
    public List<Notification> notifyAssignment(ExpertAssignedMessage message) {
        String customerSubject = "Sysops Squad: an expert has been assigned to ticket " + message.ticketKey();
        String customerBody = "Hello " + message.customerName() + ", " + message.expertName() + " ("
                + message.expertId() + ") has been assigned to your ticket \"" + message.description()
                + "\" at " + message.location() + ".";
        email.send(message.customerEmail(), customerSubject, customerBody);
        Notification customer = notifications.save(new Notification(message.ticketKey(), Notification.CUSTOMER_EMAIL,
                message.customerEmail(), customerSubject, customerBody));

        String deviceSubject = "Sysops Squad: new ticket " + message.ticketKey() + " routed to " + message.expertId();
        String deviceBody = "Ticket " + message.ticketKey() + " for " + message.customerName() + " at "
                + message.location() + ": " + message.description();
        email.send(expertDeviceAddress, deviceSubject, deviceBody);
        Notification device = notifications.save(new Notification(message.ticketKey(), Notification.EXPERT_DEVICE,
                expertDeviceAddress, deviceSubject, deviceBody));

        return List.of(customer, device);
    }
}
