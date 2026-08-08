# Production-Migration Plan

1. **Infrastructure as Code:** Rewrite Docker-Compose networking into Helm Charts for Kubernetes deployment.
2. **Database HA Migration:** Migrate the standalone Postgres container to a managed Aurora/Cloud SQL instance with PgVector extension enabled.
3. **Secret Rotation:** Remove environment variable secrets. Bind pods to a Secret Provider Class (e.g., AWS Secrets Manager via CSI driver).
4. **CI/CD Upgrades:** Replace local builds with a strict GitHub Actions pipeline: Lint -> Build -> Test -> Image Scan -> Push to ECR -> ArgoCD sync.
5. **Ingress and WAF:** Replace local port forwarding with a production Ingress controller (e.g., Nginx or ALB) coupled with a Web Application Firewall enforcing rate limits and IP rules.
