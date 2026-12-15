package com.sysops.ticketing.assignment;

import com.sysops.ticketing.common.Ticket;
import com.sysops.ticketing.common.TicketRepository;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.persistence.autoconfigure.EntityScan;
import org.springframework.data.jpa.repository.config.EnableJpaRepositories;

/**
 * assignment-service (Ticketing domain, Ticketing Quantum). Scans com.sysops.ticketing so the
 * shared entities, repositories and observability configuration in ticketing-common are found.
 */
@SpringBootApplication(scanBasePackages = "com.sysops.ticketing")
@EntityScan(basePackageClasses = Ticket.class)
@EnableJpaRepositories(basePackageClasses = TicketRepository.class)
public class AssignmentApplication {

    public static void main(String[] args) {
        SpringApplication.run(AssignmentApplication.class, args);
    }
}
