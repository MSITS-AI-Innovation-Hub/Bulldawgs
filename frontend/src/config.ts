// Deployment settings from Vite environment variables; see .env.example.
const env = import.meta.env

const config = {
  endpoint: (env.VITE_CHAT_API_URL || 'http://localhost:8765/chat').replace(/\/$/, ''),
  region: env.VITE_AWS_REGION || 'us-east-1',
  user_pool_id: env.VITE_COGNITO_USER_POOL_ID || 'us-east-1_EXAMPLE',
  client_id: env.VITE_COGNITO_CLIENT_ID || 'example-client-id',
}

export default config
