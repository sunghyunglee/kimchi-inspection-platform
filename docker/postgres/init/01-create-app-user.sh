#!/bin/bash
# PostgreSQL 컨테이너가 빈 데이터 볼륨으로 처음 켜질 때 한 번만 실행됨 (공식 이미지 규칙)
# Django가 쓰는 업무 계정(DB_USER)과 DB(DB_NAME)를 만듦. 관리자 계정(POSTGRES_USER)과 따로
# CREATEDB: Django 테스트가 test_ DB를 만들 수 있게 (9번 kimchi 계정과 같은 권한)
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
    -v app_user="$DB_USER" -v app_password="$DB_PASSWORD" -v app_db="$DB_NAME" <<'EOSQL'
CREATE ROLE :"app_user" LOGIN CREATEDB PASSWORD :'app_password';
CREATE DATABASE :"app_db" OWNER :"app_user";
EOSQL
