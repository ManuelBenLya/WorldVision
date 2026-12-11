// CloudFront Function (viewer request) on the web app's default behaviour. App routes
// (/, /dashboard, /instability?country=FRA) have no file extension: they all get
// index.html and the React router reads the path. Files such as /assets/x.js pass through.
function handler(event) {
  var request = event.request
  if (!/\.[A-Za-z0-9]+$/.test(request.uri)) {
    request.uri = '/index.html'
  }
  return request
}
