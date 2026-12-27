const dispatchUrl =
  'https://api.github.com/repos/jeysonflorescornejo13-creator/piura-ahora/actions/workflows/piura-ahora.yml/dispatches';

export default {
  async scheduled(controller, env) {
    if (!env.GITHUB_ACTIONS_TOKEN) {
      throw new Error('Falta el secreto GITHUB_ACTIONS_TOKEN');
    }
    let response;
    try {
      response = await fetch(dispatchUrl, {
        method: 'POST',
        redirect: 'error',
        headers: {
          Accept: 'application/vnd.github+json',
          Authorization: `Bearer ${env.GITHUB_ACTIONS_TOKEN}`,
          'Content-Type': 'application/json',
          'User-Agent': 'Piura-Ahora-Scheduler',
          'X-GitHub-Api-Version': '2022-11-28',
        },
        body: JSON.stringify({ ref: 'main', inputs: { origen: 'cloudflare' } }),
      });
    } catch {
      throw new Error('No se pudo contactar con GitHub Actions');
    }
    if (!response.ok) {
      throw new Error(`GitHub Actions rechazó el disparo (HTTP ${response.status})`);
    }
    console.log(`GitHub Actions aceptó el disparo de ${new Date(controller.scheduledTime).toISOString()}`);
  },
};
