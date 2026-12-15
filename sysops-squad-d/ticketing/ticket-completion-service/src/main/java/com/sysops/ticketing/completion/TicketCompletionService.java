package com.sysops.ticketing.completion;

import com.sysops.ticketing.common.Expert;
import com.sysops.ticketing.common.ExpertRepository;
import com.sysops.ticketing.common.Ticket;
import com.sysops.ticketing.common.TicketRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.Optional;

/** Stages 6 and 7 of the ticket lifecycle: mark the ticket COMPLETE and free its expert. */
@Service
public class TicketCompletionService {

    private static final Logger log = LoggerFactory.getLogger(TicketCompletionService.class);

    private final TicketRepository tickets;
    private final ExpertRepository experts;

    public TicketCompletionService(TicketRepository tickets, ExpertRepository experts) {
        this.tickets = tickets;
        this.experts = experts;
    }

    @Transactional
    public Optional<Ticket> complete(String ticketKey) {
        Optional<Ticket> found = tickets.findById(ticketKey);
        if (found.isEmpty()) {
            return Optional.empty();
        }
        Ticket ticket = found.get();
        if (Ticket.COMPLETE.equals(ticket.getStatus())) {
            return Optional.of(ticket);
        }
        if (ticket.getExpertId() != null) {
            experts.findById(ticket.getExpertId()).ifPresent(expert -> {
                expert.setStatus(Expert.AVAILABLE);
                experts.save(expert);
                log.info("Expert {} is AVAILABLE again", expert.getId());
            });
        }
        ticket.complete();
        log.info("Ticket {} is COMPLETE", ticketKey);
        return Optional.of(tickets.save(ticket));
    }
}
