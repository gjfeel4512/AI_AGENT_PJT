terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # 2026-10-13: 버킷/락 테이블 생성 완료 (수업 공유 계정, us-west-1).
  # backend 블록은 변수 보간이 안 되는 Terraform 제약 때문에 리전/계정을 하드코딩한다.
  backend "s3" {
    bucket       = "aiagentpjt-tfstate-827913617635"
    key          = "dev/terraform.tfstate"
    region       = "us-west-1"
    encrypt      = true
    use_lockfile = true # S3 자체 락(조건부 쓰기) 사용 — dynamodb_table은 deprecated
  }
}

provider "aws" {
  region = var.aws_region
}
