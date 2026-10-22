// Relative URL: the UI and API are served by the same FastAPI origin.
async function askAgent(question) {
  if (location.protocol === 'file:') throw new Error('FastAPI 서버를 실행하고 /ui/ 주소로 열어 주세요.');
  const response = await fetch('/ask', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({question})
  });
  if (!response.ok) {
    const messages = {422: '질문 형식을 확인해 주세요.', 500: 'Agent 처리 중 오류가 발생했습니다. 다시 시도해 주세요.', 502: '서버에 연결하지 못했습니다.', 504: '응답 대기 시간이 초과되었습니다.'};
    throw new Error(messages[response.status] || `요청에 실패했습니다 (${response.status}).`);
  }
  const result = await response.json();
  if (typeof result.answer !== 'string' || !Array.isArray(result.sources) || typeof result.finished !== 'boolean') throw new Error('서버 응답 형식이 올바르지 않습니다.');
  return result;
}
