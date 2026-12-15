package com.sysops.ticketing.assignment;

import com.sysops.ticketing.common.Broker;
import com.sysops.ticketing.common.Expert;
import com.sysops.ticketing.common.ExpertAssignedMessage;
import com.sysops.ticketing.common.ExpertRepository;
import com.sysops.ticketing.common.Ticket;
import com.sysops.ticketing.common.TicketCreatedMessage;
import com.sysops.ticketing.common.TicketRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;

/**
 * Stage 3 of the ticket lifecycle: record the inbound ticket in ticketing-db, match an
 * available expert by location (falling back to any available expert), store the ticketing
 * view, set the expert's status, and publish "expert assigned".
 */
@Service
public class AssignmentService {

    private static final Logger log = LoggerFactory.getLogger(AssignmentService.class);

    private final TicketRepository tickets;
    private final ExpertRepository experts;
    private final RabbitTemplate rabbitTemplate;

    public AssignmentService(TicketRepository tickets, ExpertRepository experts, RabbitTemplate rabbitTemplate) {
        this.tickets = tickets;
        this.experts = experts;
        this.rabbitTemplate = rabbitTemplate;
    }

    @Transactional
    public Ticket assign(TicketCreatedMessage message) {
        if (tickets.existsById(message.ticketKey())) {
            log.info("Ticket {} already recorded, ignoring redelivery", message.ticketKey());
            return tickets.findById(message.ticketKey()).orElseThrow();
        }

        // 1. Record the inbound work.
        Ticket ticket = tickets.save(new Ticket(message.ticketKey(), message.customerId(), message.customerName(),
                message.customerEmail(), message.description(), message.location()));

        // 2. Match an expert by location, falling back to any available expert.
        Optional<Expert> match = pickExpert(message.location());
        if (match.isEmpty()) {
            ticket.markUnassigned();
            tickets.save(ticket);
            log.warn("No expert was available for ticket {} (location {}); left UNASSIGNED. "
                    + "Complete open tickets from the handset SPA to free experts.",
                    ticket.getTicketKey(), message.location());
            return ticket;
        }

        // 3. Store the ticketing view and set the expert's status.
        Expert expert = match.get();
        expert.setStatus(Expert.ASSIGNED);
        experts.save(expert);
        ticket.assignTo(expert);
        tickets.save(ticket);
        log.info("Ticket {} assigned to {} ({}, {})", ticket.getTicketKey(), expert.getId(), expert.getName(),
                expert.getLocation());

        // 4. Publish "expert assigned". This runs inside the listener's observation scope, so the
        // outgoing message carries the same trace as the incoming one.
        ExpertAssignedMessage out = new ExpertAssignedMessage(ticket.getTicketKey(), ticket.getCustomerId(),
                ticket.getCustomerName(), ticket.getCustomerEmail(), ticket.getDescription(), ticket.getLocation(),
                expert.getId(), expert.getName(), expert.getEmail(), ticket.getStatus(),
                OffsetDateTime.now().toString());
        rabbitTemplate.convertAndSend(Broker.EXCHANGE, Broker.EXPERT_ASSIGNED, out);
        return ticket;
    }

    Optional<Expert> pickExpert(String location) {
        if (location != null && !location.isBlank()) {
            List<Expert> local = experts.findByStatusAndLocationOrderById(Expert.AVAILABLE, location.trim());
            if (!local.isEmpty()) {
                return Optional.of(local.get(0));
            }
        }
        List<Expert> any = experts.findByStatusOrderById(Expert.AVAILABLE);
        return any.isEmpty() ? Optional.empty() : Optional.of(any.get(0));
    }
}
