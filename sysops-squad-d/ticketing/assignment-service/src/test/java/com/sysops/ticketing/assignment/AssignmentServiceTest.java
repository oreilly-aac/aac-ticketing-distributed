package com.sysops.ticketing.assignment;

import com.sysops.ticketing.common.Broker;
import com.sysops.ticketing.common.Expert;
import com.sysops.ticketing.common.ExpertAssignedMessage;
import com.sysops.ticketing.common.ExpertRepository;
import com.sysops.ticketing.common.Ticket;
import com.sysops.ticketing.common.TicketCreatedMessage;
import com.sysops.ticketing.common.TicketRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.amqp.rabbit.core.RabbitTemplate;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class AssignmentServiceTest {

    private TicketRepository tickets;
    private ExpertRepository experts;
    private RabbitTemplate rabbitTemplate;
    private AssignmentService service;

    @BeforeEach
    void setUp() {
        tickets = mock(TicketRepository.class);
        experts = mock(ExpertRepository.class);
        rabbitTemplate = mock(RabbitTemplate.class);
        when(tickets.save(any(Ticket.class))).thenAnswer(inv -> inv.getArgument(0));
        when(experts.save(any(Expert.class))).thenAnswer(inv -> inv.getArgument(0));
        service = new AssignmentService(tickets, experts, rabbitTemplate);
    }

    private static TicketCreatedMessage created(String key, String location) {
        return new TicketCreatedMessage(key, "cust-1", "Jo Customer", "jo@example.com",
                "Printer on fire", location, "2026-01-01T00:00:00Z");
    }

    @Test
    void assignsLocalExpertAndPublishesExpertAssigned() {
        Expert austin = new Expert("expert-1", "Ava", "ava@example.com", "Austin, TX", Expert.AVAILABLE);
        when(experts.findByStatusAndLocationOrderById(Expert.AVAILABLE, "Austin, TX")).thenReturn(List.of(austin));

        Ticket ticket = service.assign(created("abc12345", "Austin, TX"));

        assertThat(ticket.getStatus()).isEqualTo(Ticket.ASSIGNED);
        assertThat(ticket.getExpertId()).isEqualTo("expert-1");
        assertThat(austin.getStatus()).isEqualTo(Expert.ASSIGNED);

        ArgumentCaptor<Object> payload = ArgumentCaptor.forClass(Object.class);
        verify(rabbitTemplate).convertAndSend(eq(Broker.EXCHANGE), eq(Broker.EXPERT_ASSIGNED), payload.capture());
        ExpertAssignedMessage out = (ExpertAssignedMessage) payload.getValue();
        assertThat(out.ticketKey()).isEqualTo("abc12345");
        assertThat(out.expertId()).isEqualTo("expert-1");
        assertThat(out.customerEmail()).isEqualTo("jo@example.com");
    }

    @Test
    void fallsBackToAnyAvailableExpertWhenLocationHasNone() {
        Expert boston = new Expert("expert-3", "Chloe", "chloe@example.com", "Boston, MA", Expert.AVAILABLE);
        when(experts.findByStatusAndLocationOrderById(eq(Expert.AVAILABLE), anyString())).thenReturn(List.of());
        when(experts.findByStatusOrderById(Expert.AVAILABLE)).thenReturn(List.of(boston));

        Ticket ticket = service.assign(created("def67890", "Nowhere, ZZ"));

        assertThat(ticket.getStatus()).isEqualTo(Ticket.ASSIGNED);
        assertThat(ticket.getExpertId()).isEqualTo("expert-3");
    }

    @Test
    void leavesTicketUnassignedWhenPoolIsExhausted() {
        when(experts.findByStatusAndLocationOrderById(eq(Expert.AVAILABLE), anyString())).thenReturn(List.of());
        when(experts.findByStatusOrderById(Expert.AVAILABLE)).thenReturn(List.of());

        Ticket ticket = service.assign(created("ghi13579", "Denver, CO"));

        assertThat(ticket.getStatus()).isEqualTo(Ticket.UNASSIGNED);
        assertThat(ticket.getExpertId()).isNull();
        verify(rabbitTemplate, never()).convertAndSend(anyString(), anyString(), any(Object.class));
    }

    @Test
    void ignoresRedeliveryOfAnAlreadyRecordedTicket() {
        Ticket existing = new Ticket("abc12345", "cust-1", "Jo", "jo@example.com", "desc", "Austin, TX");
        when(tickets.existsById("abc12345")).thenReturn(true);
        when(tickets.findById("abc12345")).thenReturn(java.util.Optional.of(existing));

        Ticket ticket = service.assign(created("abc12345", "Austin, TX"));

        assertThat(ticket).isSameAs(existing);
        verify(rabbitTemplate, never()).convertAndSend(anyString(), anyString(), any(Object.class));
    }

    @Test
    void seedPoolHasEightExpertsAcrossFourLocations() {
        assertThat(ExpertSeeder.POOL).hasSize(8);
        assertThat(ExpertSeeder.POOL).extracting(Expert::getLocation)
                .containsOnly("Austin, TX", "Boston, MA", "Denver, CO", "Seattle, WA");
        assertThat(ExpertSeeder.POOL).extracting(Expert::getId).contains("expert-1", "expert-8");
        assertThat(ExpertSeeder.POOL).allMatch(e -> Expert.AVAILABLE.equals(e.getStatus()));
    }
}
