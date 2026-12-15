package com.sysops.ticketing.completion;

import com.sysops.ticketing.common.Expert;
import com.sysops.ticketing.common.ExpertRepository;
import com.sysops.ticketing.common.Ticket;
import com.sysops.ticketing.common.TicketRepository;
import org.junit.jupiter.api.Test;

import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class TicketCompletionServiceTest {

    @Test
    void completesTicketAndFreesExpert() {
        TicketRepository tickets = mock(TicketRepository.class);
        ExpertRepository experts = mock(ExpertRepository.class);
        Expert expert = new Expert("expert-1", "Ava", "ava@example.com", "Austin, TX", Expert.ASSIGNED);
        Ticket ticket = new Ticket("abc12345", "cust-1", "Jo", "jo@example.com", "desc", "Austin, TX");
        ticket.assignTo(expert);
        when(tickets.findById("abc12345")).thenReturn(Optional.of(ticket));
        when(tickets.save(any(Ticket.class))).thenAnswer(inv -> inv.getArgument(0));
        when(experts.findById("expert-1")).thenReturn(Optional.of(expert));
        when(experts.save(any(Expert.class))).thenAnswer(inv -> inv.getArgument(0));

        Optional<Ticket> done = new TicketCompletionService(tickets, experts).complete("abc12345");

        assertThat(done).isPresent();
        assertThat(done.get().getStatus()).isEqualTo(Ticket.COMPLETE);
        assertThat(done.get().getCompletedAt()).isNotNull();
        assertThat(expert.getStatus()).isEqualTo(Expert.AVAILABLE);
    }

    @Test
    void unknownTicketIsEmpty() {
        TicketRepository tickets = mock(TicketRepository.class);
        when(tickets.findById("nope")).thenReturn(Optional.empty());
        assertThat(new TicketCompletionService(tickets, mock(ExpertRepository.class)).complete("nope")).isEmpty();
    }
}
