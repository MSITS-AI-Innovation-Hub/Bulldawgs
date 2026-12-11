# Pass the state bucket at init: terraform init -backend-config="bucket=<your-state-bucket>"
terraform {
  backend "s3" {
    key          = "pi-assistant/runbook-dev/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
}
