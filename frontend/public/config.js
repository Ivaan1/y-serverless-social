// URLs de las funciones Lambda (URL de función). Son públicas por diseño: no son secretos.
// La protección real está en el backend (token de sesión) y en el CORS de cada función.
// Sustituye los valores por las URLs reales antes de desplegar (terminan en "/").
window.Y_CONFIG = Object.freeze({
  loginUrl: "https://gtk2hxcvnrrlw6vwf5nsrvyc3y0pknko.lambda-url.us-east-1.on.aws/",
  validateSessionUrl: "https://wf32t5b7abjvb7bkmsmaflpk240yjytl.lambda-url.us-east-1.on.aws/",
  uploadUrlUrl: "https://ftycrx66grtn4si3lntwsjvqki0xcvyo.lambda-url.us-east-1.on.aws/",
  createPostUrl: "https://inawp4l4gxl4vscy2xdnhqnvbi0uetjs.lambda-url.us-east-1.on.aws/",
  logoutUrl: "https://ki6lmk7tnlwbd24ssqtlf7dz2u0nvgfh.lambda-url.us-east-1.on.aws/",
  getPostsUrl: "https://dl7lsmkw2ngmjtvsk2zd5dfuea0qupeh.lambda-url.us-east-1.on.aws/",
  // Ampliaciones
  registerUrl: "https://3cb7vpopx663njxm5z23d5ybea0oibpv.lambda-url.us-east-1.on.aws/",
  searchUsersUrl: "https://dqxaglxh7f6dlto3kmig2744540cntte.lambda-url.us-east-1.on.aws/",
  followUrl: "https://lqiemaufof6n7mxvdvnptfput40dlslk.lambda-url.us-east-1.on.aws/",
  getFeedUrl: "https://ez6ecnpeuuotektta7bjd42tri0exrmu.lambda-url.us-east-1.on.aws/",
});
