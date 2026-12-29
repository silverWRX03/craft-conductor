module.exports = async (page, u, a) => {
await u.go(a.sid,'backups'); return await u.restore(a.name, a.do)
};
