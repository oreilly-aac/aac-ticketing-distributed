package com.sysops.ticketing.common;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface ExpertRepository extends JpaRepository<Expert, String> {

    List<Expert> findByStatusAndLocationOrderById(String status, String location);

    List<Expert> findByStatusOrderById(String status);

    List<Expert> findAllByOrderById();
}
