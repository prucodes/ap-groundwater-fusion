/** The sheet's address: "Y.S.R Kadapa" is ysr-kadapa, "Sri Potti Sriramulu Nellore" is sri-potti-sriramulu-nellore. */
export const districtSlug = (name: string) => name.toLowerCase().replace(/^y\.s\.r\s*/, "ysr ").replace(/[^a-z]+/g, "-").replace(/^-|-$/g, "");
