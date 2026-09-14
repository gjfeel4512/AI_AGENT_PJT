terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # 상태 파일을 팀이 공유하려면 S3 백엔드를 쓰는 걸 권장.
  # 버킷을 먼저 수동으로(또는 별도 부트스트랩 terraform으로) 만든 뒤 아래 주석을 해제한다.
  # backend "s3" {
  #   bucket = "dartline-terraform-state"
  #   key    = "dev/terraform.tfstate"
  #   region = "ap-northeast-2"
  # }
}

provider "aws" {
  region = var.aws_region
}
