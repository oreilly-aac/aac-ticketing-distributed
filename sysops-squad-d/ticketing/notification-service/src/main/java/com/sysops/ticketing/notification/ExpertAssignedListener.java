package com.sysops.ticketing.notification;

import com.sysops.ticketing.common.Broker;
import com.sysops.ticketing.common.ExpertAssignedMessage;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.stereotype.Component;

/** Consumes "expert assigned" from assignment-service. Asynchronous hop 2 of the saga. */
@Component
public class ExpertAssignedListener {

    private static final Logger log = LoggerFactory.getLogger(ExpertAssignedListener.class);

    private final NotificationService notificationService;

    public ExpertAssignedListener(NotificationService notificationService) {
        this.notificationService = notificationService;
    }

    @RabbitListener(queues = Broker.EXPERT_ASSIGNED)
    public void onExpertAssigned(ExpertAssignedMessage message) {
        log.info("Received expert.assigned for ticket {} (expert {})", message.ticketKey(), message.expertId());
        notificationService.notifyAssignment(message);
    }
}
