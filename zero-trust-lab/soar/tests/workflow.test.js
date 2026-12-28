// Exécute le code réellement contenu dans workflow.json, sans démarrer n8n.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');

const wf = JSON.parse(readFileSync(join(__dirname, '..', 'n8n', 'workflow.json'), 'utf8'));
const noeud = (nom) => wf.nodes.find((n) => n.name === nom);
const executer = (nom, json) =>
  new Function('$input', noeud(nom).parameters.jsCode)({ first: () => ({ json }) })[0].json;
const alerte = (srcip, plus = {}) => ({
  body: {
    srcip,
    timestamp: '2026-12-23T18:33:04.214+0000',
    rule: { id: '30305', level: 5, description: 'Apache', mitre: [] },
    agent: { name: 'server-nextcloud' },
    ...plus,
  },
});
const trier = (...args) => executer('Trier et enrichir', alerte(...args));

test('Kali est blocable et enrichie', () => {
  const r = trier('10.10.5.50');
  assert.equal(r.bloquable, true);
  assert.equal(r.segment, 'ATTACKER');
  assert.equal(r.alerte_le, '2026-12-23T18:33:04.214Z');
});

test('les machines du lab, la passerelle et Internet ne sont jamais blocables', () => {
  for (const ip of ['10.10.2.10', '10.10.3.30', '10.10.1.50', '10.10.6.10', '10.10.5.1', '10.10.5.0', '10.10.5.255', '8.8.8.8']) {
    assert.equal(trier(ip).bloquable, false, ip);
  }
});

test('les entrées invalides sont refusées', () => {
  for (const ip of ['', '10.10.5.999', '10.10.5.050', '10.10.5.50/8', '10.10.5.50\n', '::1']) {
    assert.throws(() => trier(ip), /refusée/, JSON.stringify(ip));
  }
  assert.throws(() => trier('10.10.5.50', { rule: { id: '5501' } }), /refusée/);
  assert.throws(() => trier('10.10.5.50', { timestamp: 'hier' }), /refusée/);
});

test('deux alertes de la même attaque ont la même clé', () => {
  assert.equal(trier('10.10.5.50').cle, trier('10.10.5.50', { full_log: 'autre' }).cle);
});

test('sans réponse explicite, aucun blocage', () => {
  const lire = (json) => executer('Lire la décision', json).decision;
  assert.equal(lire({ decision: 'Bloquer' }), 'bloquer');
  assert.equal(lire({ decision: 'Refuser' }), 'refuser');
  assert.equal(lire({}), 'expire');
});

test('le blocage passe toujours par la décision humaine', () => {
  const parents = (cible) =>
    Object.entries(wf.connections).flatMap(([source, { main }]) =>
      main.flatMap((liens, sortie) => liens.filter((l) => l.node === cible).map(() => [source, sortie])));
  assert.deepEqual(parents('Bloquer dans OPNsense'), [['Approuvé ?', 0]]);
  assert.deepEqual(parents('Approuvé ?'), [['Lire la décision', 0]]);
  assert.deepEqual(parents('Lire la décision'), [['Attendre la décision', 0]]);
  assert.deepEqual(parents('Attendre la décision'), [['Blocage permis ?', 0]]);
});

test('le webhook est authentifié et aucun identifiant n\'est exporté', () => {
  assert.equal(noeud('Alerte Wazuh').parameters.authentication, 'headerAuth');
  assert.ok(wf.nodes.every((n) => !n.credentials));
  assert.equal(wf.active, false);
});

test('toutes les connexions et références visent un nœud existant', () => {
  const noms = new Set(wf.nodes.map((n) => n.name));
  for (const [source, { main }] of Object.entries(wf.connections)) {
    assert.ok(noms.has(source), source);
    main.flat().forEach((l) => assert.ok(noms.has(l.node), l.node));
  }
  for (const [, nom] of JSON.stringify(wf).matchAll(/\$\('([^']+)'\)/g)) assert.ok(noms.has(nom), nom);
});
