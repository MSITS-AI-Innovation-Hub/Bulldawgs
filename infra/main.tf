# Private S3 bucket for agency content kept out of Git.

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = "us-east-1"
}

data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "content" {
  bucket = "pi-assistant-content-${data.aws_caller_identity.current.account_id}"
}

output "bucket_name" {
  value = aws_s3_bucket.content.bucket
}
