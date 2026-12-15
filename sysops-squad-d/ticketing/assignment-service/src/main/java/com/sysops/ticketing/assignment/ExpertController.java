package com.sysops.ticketing.assignment;

import com.sysops.ticketing.common.Expert;
import com.sysops.ticketing.common.ExpertRepository;
import com.sysops.ticketing.common.Ticket;
import com.sysops.ticketing.common.TicketRepository;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/** Read-only API: the expert pool and the tickets this service has processed. */
@RestController
public class ExpertController {

    private final ExpertRepository experts;
    private final TicketRepository tickets;

    public ExpertController(ExpertRepository experts, TicketRepository tickets) {
        this.experts = experts;
        this.tickets = tickets;
    }

    @GetMapping("/experts")
    public List<Expert> listExperts() {
        return experts.findAllByOrderById();
    }

    @GetMapping("/experts/{id}")
    public ResponseEntity<Expert> getExpert(@PathVariable String id) {
        return experts.findById(id).map(ResponseEntity::ok).orElse(ResponseEntity.notFound().build());
    }

    @GetMapping("/assignments")
    public List<Ticket> listAssignments() {
        return tickets.findAllByOrderByReceivedAtDesc();
    }
}
