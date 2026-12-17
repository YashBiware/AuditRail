package com.auditrail.config;

import com.auditrail.entity.ApiKey;
import com.auditrail.entity.ChainHead;
import com.auditrail.entity.Organization;
import com.auditrail.entity.User;
import com.auditrail.repository.ApiKeyRepository;
import com.auditrail.repository.ChainHeadRepository;
import com.auditrail.repository.OrganizationRepository;
import com.auditrail.repository.UserRepository;
import com.auditrail.util.HashUtil;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.CommandLineRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;
import org.springframework.security.crypto.password.PasswordEncoder;

@Configuration
@Profile("dev")
public class DevDataInitializer {

    private static final Logger log = LoggerFactory.getLogger(DevDataInitializer.class);

    @Bean
    public CommandLineRunner initDevSeedData(
            OrganizationRepository orgRepo,
            UserRepository userRepo,
            ChainHeadRepository chainHeadRepo,
            ApiKeyRepository apiKeyRepo,
            PasswordEncoder passwordEncoder
    ) {
        return args -> {
            log.info("Checking development seed organizations...");

            // 1. Acme Global Logistics
            String acmeOrgId = "00000000-0000-0000-0000-000000000001";
            if (!orgRepo.existsById(acmeOrgId)) {
                Organization org = new Organization();
                org.setId(acmeOrgId);
                org.setName("Acme Global Logistics");
                org.setSlug("acme-global");
                org.setStatus("ACTIVE");
                orgRepo.save(org);

                ChainHead head = new ChainHead();
                head.setOrganizationId(acmeOrgId);
                head.setLatestSequenceNumber(0L);
                head.setLatestEventHash("0000000000000000000000000000000000000000000000000000000000000000");
                chainHeadRepo.save(head);

                User admin = new User();
                admin.setId("00000000-0000-0000-0000-000000000010");
                admin.setOrganizationId(acmeOrgId);
                admin.setEmail("admin@acme-logistics.com");
                admin.setPasswordHash(passwordEncoder.encode("Admin@AuditRail2026!"));
                admin.setRole("ADMIN");
                admin.setAccountStatus("ACTIVE");
                admin.setTotpEnabled(false);
                userRepo.save(admin);

                ApiKey key = new ApiKey();
                key.setId("00000000-0000-0000-0000-000000000020");
                key.setOrganizationId(acmeOrgId);
                key.setKeyPrefix("ar_live_demo01");
                key.setKeyHash(HashUtil.sha256Hex("ar_live_demo01_acme_secret_key_9981"));
                key.setLabel("Acme SAP Gateway");
                key.setStatus("ACTIVE");
                key.setCreatedByUserId(admin.getId());
                apiKeyRepo.save(key);

                log.info("Initialized default Acme Global Logistics organization.");
            }

            // 2. Sandbox Test Bank
            String testOrgId = "11111111-1111-1111-1111-111111111111";
            String testKeyHash = "91cc2e501534a12e9831f1e87f6c21970be151b275fb34e16b6e9a6dbf8a2593";
            if (!orgRepo.existsById(testOrgId)) {
                Organization org = new Organization();
                org.setId(testOrgId);
                org.setName("Sandbox Test Bank");
                org.setSlug("sandbox-test-bank");
                org.setStatus("ACTIVE");
                orgRepo.save(org);

                ChainHead head = new ChainHead();
                head.setOrganizationId(testOrgId);
                head.setLatestSequenceNumber(0L);
                head.setLatestEventHash("0000000000000000000000000000000000000000000000000000000000000000");
                chainHeadRepo.save(head);

                User admin = new User();
                admin.setId("11111111-1111-1111-1111-111111111110");
                admin.setOrganizationId(testOrgId);
                admin.setEmail("admin@sandboxtestbank.com");
                admin.setPasswordHash(passwordEncoder.encode("Admin@AuditRail2026!"));
                admin.setRole("ADMIN");
                admin.setAccountStatus("ACTIVE");
                admin.setTotpEnabled(false);
                userRepo.save(admin);

                ApiKey key = apiKeyRepo.findByKeyHashAndStatus(testKeyHash, "ACTIVE").orElseGet(() -> {
                    ApiKey k = new ApiKey();
                    k.setId("11111111-1111-1111-1111-111111111120");
                    return k;
                });
                key.setOrganizationId(testOrgId);
                key.setKeyPrefix("ar_live_admin");
                key.setKeyHash(testKeyHash);
                key.setLabel("Sandbox Test Bank Ingestion Key");
                key.setStatus("ACTIVE");
                key.setCreatedByUserId(admin.getId());
                apiKeyRepo.save(key);

                log.info("Initialized default Sandbox Test Bank organization with user key.");
            } else {
                // Ensure existing org name and API key match
                Organization existing = orgRepo.findById(testOrgId).get();
                existing.setName("Sandbox Test Bank");
                existing.setSlug("sandbox-test-bank");
                orgRepo.save(existing);

                ApiKey key = apiKeyRepo.findByKeyHashAndStatus(testKeyHash, "ACTIVE")
                        .or(() -> apiKeyRepo.findAllByOrganizationId(testOrgId).stream().findFirst())
                        .orElseGet(() -> {
                            ApiKey k = new ApiKey();
                            k.setId(java.util.UUID.randomUUID().toString());
                            return k;
                        });
                key.setOrganizationId(testOrgId);
                key.setKeyPrefix("ar_live_admin");
                key.setKeyHash(testKeyHash);
                key.setLabel("Sandbox Test Bank Ingestion Key");
                key.setStatus("ACTIVE");
                apiKeyRepo.save(key);

                User testAdmin = userRepo.findByOrganizationIdAndEmail(testOrgId, "admin@sandboxtestbank.com")
                        .or(() -> userRepo.findById("11111111-1111-1111-1111-111111111110"))
                        .orElseGet(() -> {
                            User u = new User();
                            u.setId("11111111-1111-1111-1111-111111111110");
                            u.setOrganizationId(testOrgId);
                            return u;
                        });
                testAdmin.setOrganizationId(testOrgId);
                testAdmin.setEmail("admin@sandboxtestbank.com");
                testAdmin.setPasswordHash(passwordEncoder.encode("Admin@AuditRail2026!"));
                testAdmin.setRole("ADMIN");
                testAdmin.setAccountStatus("ACTIVE");
                testAdmin.setTotpEnabled(false);
                testAdmin.setFailedLoginAttempts(0);
                testAdmin.setLockedUntil(null);
                userRepo.save(testAdmin);

                log.info("Updated Sandbox Test Bank admin user and API key.");
            }

            log.info("Dev seed organizations check complete.");
        };
    }
}
