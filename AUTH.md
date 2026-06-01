# API 认证扩展指南

本文档说明如何将 drift-gateway 的 API 认证从当前 API Key 占位扩展为 JWT/OAuth2。

## 当前实现

当前 `verify_api_key` 函数检查 `X-API-Key` 请求头：

```python
def verify_api_key(x_api_key: Optional[str] = Header(None)) -> str:
    if x_api_key is None:
        raise HTTPException(status_code=401, detail="Missing X-API-Key header")
    if x_api_key != CONFIG.API_KEY:
        raise HTTPException(status_code=403, detail="Invalid API key")
    return x_api_key
```

## 扩展为 JWT

### 1. 安装依赖

```bash
pip install python-jose[cryptography] passlib[bcrypt]
```

### 2. 添加 JWT 配置到 .env.example

```env
JWT_SECRET=your-secret-key-here
JWT_ALGORITHM=HS256
JWT_EXPIRATION_MINUTES=30
```

### 3. JWT 验证函数

```python
from jose import jwt, JWTError
from datetime import datetime, timedelta

def verify_jwt_token(token: str) -> dict:
    try:
        payload = jwt.decode(
            token,
            CONFIG.JWT_SECRET,
            algorithms=[CONFIG.JWT_ALGORITHM]
        )
        if payload.get("exp") and datetime.fromtimestamp(payload["exp"]) < datetime.now():
            raise HTTPException(status_code=401, detail="Token expired")
        return payload
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")

def verify_api_key_or_jwt(
    x_api_key: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
) -> str:
    # Check API Key first
    if x_api_key:
        if x_api_key == CONFIG.API_KEY:
            return x_api_key
        raise HTTPException(status_code=403, detail="Invalid API key")

    # Check Bearer token
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
        payload = verify_jwt_token(token)
        return payload.get("sub", "jwt_user")

    raise HTTPException(status_code=401, detail="Missing authentication")
```

### 4. 在端点中使用

```python
@app.post("/intake")
async def intake(
    request: IntakeRequest,
    api_key: str = Depends(verify_api_key_or_jwt),
):
    # ...
```

## 扩展为 OAuth2

### 1. 安装依赖

```bash
pip install authlib
```

### 2. OAuth2 依赖声明

```python
from fastapi.security import OAuth2PasswordBearer

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

async def verify_oauth2(token: str = Depends(oauth2_scheme)) -> str:
    # Verify token with OAuth2 provider
    # Return user identifier
    pass
```

### 3. 令牌端点示例

```python
@app.post("/token")
async def create_token(
    form_data: OAuth2PasswordRequestForm = Depends()
):
    # Validate credentials against user database
    # Return JWT access token
    access_token = jwt.encode(
        {"sub": form_data.username, "exp": datetime.utcnow() + timedelta(minutes=30)},
        CONFIG.JWT_SECRET,
        algorithm=CONFIG.JWT_ALGORITHM
    )
    return {"access_token": access_token, "token_type": "bearer"}
```

## 生产环境建议

1. **始终使用 HTTPS** 传输认证信息
2. **定期轮换** JWT_SECRET
3. **实现令牌吊销机制**（如 Redis 黑名单）
4. **添加审计日志** 记录所有认证事件
5. **实现 rate limiting** 防止暴力攻击

## 相关文件

- `src/drift_gateway/api/routes.py` - API 路由与认证逻辑
- `.env.example` - 环境变量配置
- `config.toml` - 阈值与服务配置