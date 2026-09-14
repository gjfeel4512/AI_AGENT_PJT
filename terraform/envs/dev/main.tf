module "network" {
  source = "../../modules/network"

  project_name = var.project_name
  environment  = var.environment

  # 아래 값들은 기본값을 그대로 쓰거나 필요에 맞게 조정.
  # vpc_cidr             = "10.20.0.0/16"
  # azs                  = ["ap-northeast-2a", "ap-northeast-2c"]
  # public_subnet_cidrs  = ["10.20.0.0/24", "10.20.1.0/24"]
  # private_subnet_cidrs = ["10.20.10.0/24", "10.20.11.0/24"]
  single_nat_gateway = true # dev는 비용 절약을 위해 NAT 1개만 사용
}

# 다음 모듈들(storage, kafka, eks, vector-db, airflow, agent-service)은
# network 모듈의 output(vpc_id, private_subnet_ids 등)을 입력으로 받아 이어서 추가할 예정.
