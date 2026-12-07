variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "eu-north-1"
}

variable "aws_profile" {
  description = "AWS CLI profile"
  type        = string
  default     = "anna-cloud-free"
}

variable "project_name" {
  description = "Project resource name prefix"
  type        = string
  default     = "cloud-lab3"
}