package com.sysops.ticketing.assignment;

import com.sysops.ticketing.common.Broker;
import com.sysops.ticketing.common.TicketCreatedMessage;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.stereotype.Component;

/** Consumes "ticket created" from the Customer domain. Asynchronous hop 1 of the saga. */
@Component
public class TicketCreatedListener {

    private static final Logger log = LoggerFactory.getLogger(TicketCreatedListener.class);

    private final AssignmentService assignmentService;

    public TicketCreatedListener(AssignmentService assignmentService) {
        this.assignmentService = assignmentService;
    }

    @RabbitListener(queues = Broker.TICKET_CREATED)
    public void onTicketCreated(TicketCreatedMessage message) {
        log.info("Received ticket.created for ticket {} from customer {}", message.ticketKey(), message.customerId());
        assignmentService.assign(message);
    }
}
