package com.sysops.ticketing.assignment;

import com.sysops.ticketing.common.Expert;
import com.sysops.ticketing.common.ExpertRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.stereotype.Component;

import java.util.List;

/**
 * Seeds the expert pool on every boot, idempotently: an expert is created only when its id is
 * absent, so an existing table is never duplicated and a fresh (or ephemeral) database is
 * always repopulated. Eight experts across four locations, all AVAILABLE.
 */
@Component
public class ExpertSeeder implements ApplicationRunner {

    private static final Logger log = LoggerFactory.getLogger(ExpertSeeder.class);

    static final List<Expert> POOL = List.of(
            new Expert("expert-1", "Ava Richards", "wmrichards1@gmail.com", "Austin, TX", Expert.AVAILABLE),
            new Expert("expert-2", "Ben Ortiz", "expert-2@sysops.example", "Austin, TX", Expert.AVAILABLE),
            new Expert("expert-3", "Chloe Nguyen", "expert-3@sysops.example", "Boston, MA", Expert.AVAILABLE),
            new Expert("expert-4", "Dev Patel", "expert-4@sysops.example", "Boston, MA", Expert.AVAILABLE),
            new Expert("expert-5", "Elena Rossi", "expert-5@sysops.example", "Denver, CO", Expert.AVAILABLE),
            new Expert("expert-6", "Femi Adeyemi", "expert-6@sysops.example", "Denver, CO", Expert.AVAILABLE),
            new Expert("expert-7", "Grace Kim", "expert-7@sysops.example", "Seattle, WA", Expert.AVAILABLE),
            new Expert("expert-8", "Hugo Larsen", "expert-8@sysops.example", "Seattle, WA", Expert.AVAILABLE));

    private final ExpertRepository experts;

    public ExpertSeeder(ExpertRepository experts) {
        this.experts = experts;
    }

    @Override
    public void run(ApplicationArguments args) {
        int created = 0;
        for (Expert expert : POOL) {
            if (!experts.existsById(expert.getId())) {
                experts.save(expert);
                created++;
            }
        }
        log.info("Expert pool seeded: {} created, {} already present", created, POOL.size() - created);
    }
}
