// Relative URL: the UI and API are served by the same FastAPI origin.
// history: the server is stateless, so the caller holds the message log (AskResponse.messages
// from the previous turn) and sends it back on the next call to continue the conversation.
async function askAgent(question, history = [], requestId) {
  if (location.protocol === 'file:') throw new Error('FastAPI 서버를 실행하고 /ui/ 주소로 열어 주세요.');
  const response = await fetch('/ask', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({question, history:history.slice(-20), request_id:requestId})
  });
  if (!response.ok) {
    const messages = {422: '질문 형식을 확인해 주세요.', 500: 'Agent 처리 중 오류가 발생했습니다. 다시 시도해 주세요.', 502: '서버에 연결하지 못했습니다.', 504: '응답 대기 시간이 초과되었습니다.'};
    throw new Error(messages[response.status] || `요청에 실패했습니다 (${response.status}).`);
  }
  const result = await response.json();
  if (typeof result.answer !== 'string' || !Array.isArray(result.sources) || typeof result.finished !== 'boolean' || !Array.isArray(result.messages)) throw new Error('서버 응답 형식이 올바르지 않습니다.');
  if (result.reports!==undefined&&!Array.isArray(result.reports)) throw new Error('리포트 응답 형식이 올바르지 않습니다.');
  return result;
}

// 메인 화면 지수 캐러셀용. 실패해도 예외를 던지지 않고 빈 배열을 돌려준다 - 지수 조회 실패가
// 채팅 기능 전체를 막으면 안 된다(agent-api의 /ui처럼 Supervisor가 아닌 origin에서 열렸을 때도 포함).
async function fetchIndices() {
  if (location.protocol === 'file:') return [];
  try {
    const response = await fetch('/indices');
    if (!response.ok) return [];
    const result = await response.json();
    return Array.isArray(result.indices) ? result.indices : [];
  } catch (err) {
    return [];
  }
}
