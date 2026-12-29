module.exports = async (page, u, a) => {
await u.go(a.sid,'updates'); return await u.check()
};
