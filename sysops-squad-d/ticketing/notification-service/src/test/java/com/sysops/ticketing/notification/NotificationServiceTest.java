package com.sysops.ticketing.notification;

import com.sysops.ticketing.common.ExpertAssignedMessage;
import com.sysops.ticketing.common.Notification;
import com.sysops.ticketing.common.NotificationRepository;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class NotificationServiceTest {

    @Test
    void emailsCustomerAndRoutesTicketToExpertDevice() {
        NotificationRepository repo = mock(NotificationRepository.class);
        when(repo.save(any(Notification.class))).thenAnswer(inv -> inv.getArgument(0));
        NotificationService service = new NotificationService(repo, new EmailStub(), "wmrichards1@gmail.com");

        ExpertAssignedMessage message = new ExpertAssignedMessage("abc12345", "cust-1", "Jo Customer",
                "jo@example.com", "Printer on fire", "Austin, TX", "expert-1", "Ava Richards",
                "wmrichards1@gmail.com", "ASSIGNED", "2026-01-01T00:00:00Z");

        List<Notification> sent = service.notifyAssignment(message);

        assertThat(sent).hasSize(2);
        assertThat(sent.get(0).getKind()).isEqualTo(Notification.CUSTOMER_EMAIL);
        assertThat(sent.get(0).getRecipient()).isEqualTo("jo@example.com");
        assertThat(sent.get(0).getBody()).contains("expert-1");
        assertThat(sent.get(1).getKind()).isEqualTo(Notification.EXPERT_DEVICE);
        assertThat(sent.get(1).getRecipient()).isEqualTo("wmrichards1@gmail.com");
        assertThat(sent.get(1).getSubject()).contains("abc12345");
    }
}
