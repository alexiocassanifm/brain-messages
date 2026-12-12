import { defineRailway, project, service, volume } from "railway/iac";

export const partial = "brain-messages";

export default defineRailway(() => {
  const data = volume("brain-messages-data");
  const mailbox = service("mailbox", {
    build: { builder: "DOCKERFILE", dockerfilePath: "Dockerfile" },
    deploy: { sleepApplication: false, restartPolicyType: "ALWAYS" },
    replicas: 1,
    healthcheck: "/health",
    healthcheckTimeout: 300,
    env: { RAILWAY_RUN_UID: "0" },
    volumeMounts: { "/data": data },
  });
  return project("brain-messages", { resources: [mailbox, data] });
});
