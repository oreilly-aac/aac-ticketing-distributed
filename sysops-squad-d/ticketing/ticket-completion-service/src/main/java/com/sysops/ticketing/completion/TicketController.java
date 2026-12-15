package com.sysops.ticketing.completion;

import com.sysops.ticketing.common.Ticket;
import com.sysops.ticketing.common.TicketRepository;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/** The ticketing view of tickets, and the synchronous completion call the handset SPA makes. */
@RestController
public class TicketController {

    private final TicketRepository tickets;
    private final TicketCompletionService completion;

    public TicketController(TicketRepository tickets, TicketCompletionService completion) {
        this.tickets = tickets;
        this.completion = completion;
    }

    @GetMapping("/tickets")
    public List<Ticket> list(@RequestParam(name = "status", required = false) String status) {
        if (status != null && !status.isBlank()) {
            return tickets.findByStatusOrderByReceivedAtDesc(status.toUpperCase());
        }
        return tickets.findAllByOrderByReceivedAtDesc();
    }

    @GetMapping("/tickets/{ticketKey}")
    public ResponseEntity<Ticket> get(@PathVariable String ticketKey) {
        return tickets.findById(ticketKey).map(ResponseEntity::ok).orElse(ResponseEntity.notFound().build());
    }

    @PostMapping("/tickets/{ticketKey}/complete")
    public ResponseEntity<Ticket> complete(@PathVariable String ticketKey) {
        return completion.complete(ticketKey).map(ResponseEntity::ok).orElse(ResponseEntity.notFound().build());
    }
}
