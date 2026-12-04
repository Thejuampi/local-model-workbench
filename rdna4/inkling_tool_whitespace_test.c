#define main ie_serve_main
#include "../src/serve.c"
#undef main

#include <assert.h>

static const char tool_header[] = "<|message_model|><|content_invoke_tool_json|>";
static const char message_end[] = "<|end_message|>";
static const jval tools = {.t = J_ARR};
static const char shell_call[] =
    "{\"name\":\"powershell\",\"args\":{\"command\":\"Get-Content C:\\\\repo\\\\client.go\r\n"
    "\t$old = '\tCode int \x60json:\\\"code\\\"\x60'\nWrite-Output $old\"}}";
static const char edit_call[] =
    "{\"name\":\"edit\",\"args\":{\"path\":\"C:\\\\repo\\\\client.go\","
    "\"old_str\":\"\tCode int \x60json:\\\"code\\\"\x60\r\n\","
    "\"new_str\":\"\tCode int \x60json:\\\"code\\\"\x60\r\n\tExtra string\n\"}}";

static void check_buffered_and_plain_output(void) {
  job j = {.tools = &tools};
  sb_puts(&j.all, tool_header);
  sb_puts(&j.all, shell_call);
  sb_puts(&j.all, message_end);
  ink_flush(&j, 1);
  assert(j.ink_n_calls == 1 && !j.ink_stream_invalid && j.ink_content.n == 0);
  sb_puts(&j.ink_calls, "]");
  jval *calls = json_parse(j.ink_calls.p, j.ink_calls.n, NULL, 0);
  assert(calls && calls->t == J_ARR);
  const jval *func = json_get(calls->kid, "function");
  assert(!strcmp(json_get(func, "name")->str, "powershell"));
  const jval *arg_text = json_get(func, "arguments");
  jval *args = json_parse(arg_text->str, arg_text->slen, NULL, 0);
  assert(args);
  assert(!strcmp(json_get(args, "command")->str,
                 "Get-Content C:\\repo\\client.go\r\n\t$old = '\tCode int \x60json:\"code\"\x60'\nWrite-Output $old"));
  json_free(args);
  json_free(calls);
  sb_free(&j.all);
  sb_free(&j.ink_calls);

  j = (job){.tools = &tools};
  sb_puts(&j.all, "<|message_model|><|content_text|>");
  sb_puts(&j.all, shell_call);
  sb_puts(&j.all, message_end);
  ink_flush(&j, 1);
  assert(j.ink_n_calls == 0 && !strcmp(j.ink_content.p, shell_call));
  sb_free(&j.all);
  sb_free(&j.ink_content);
  assert(!json_parse(shell_call, strlen(shell_call), NULL, 0));
  sbuf name = {0}, arg = {0};
  const char invalid[] = "{\"name\":\"edit\",\"args\":{\"old_str\":\"bad\x01\"}}";
  assert(!chat_parse_inkling2_tool(invalid, strlen(invalid), &name, &arg));
}

static void check_streamed_edit(void) {
  const int listener = socket(AF_INET, SOCK_STREAM, 0);
  assert(listener >= 0);
  struct sockaddr_in addr = {.sin_family = AF_INET};
  addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  assert(!bind(listener, (struct sockaddr *)&addr, sizeof addr));
  assert(!listen(listener, 1));
  socklen_t n = sizeof addr;
  assert(!getsockname(listener, (struct sockaddr *)&addr, &n));
  const int client = socket(AF_INET, SOCK_STREAM, 0);
  assert(client >= 0 && !connect(client, (struct sockaddr *)&addr, sizeof addr));
  const int server = accept(listener, NULL, NULL);
  assert(server >= 0);
  job j = {.tools = &tools, .stream = 1, .fd = server};
  sb_puts(&j.all, tool_header);
  for (size_t i = 0; i < strlen(edit_call); i++) {
    sb_add(&j.all, edit_call + i, 1);
    ink_flush(&j, 0);
  }
  assert(j.tcs_sent[0].n > 0 && j.ink_n_calls == 0);
  sb_puts(&j.all, message_end);
  ink_flush(&j, 1);
  assert(j.ink_n_calls == 1 && !j.ink_stream_invalid && !j.dead && j.ink_content.n == 0);
  jval *args = json_parse(j.tcs_sent[0].p, j.tcs_sent[0].n, NULL, 0);
  assert(args);
  assert(!strcmp(json_get(args, "path")->str, "C:\\repo\\client.go"));
  assert(!strcmp(json_get(args, "old_str")->str, "\tCode int \x60json:\"code\"\x60\r\n"));
  assert(!strcmp(json_get(args, "new_str")->str, "\tCode int \x60json:\"code\"\x60\r\n\tExtra string\n"));
  json_free(args);
  sb_free(&j.tcs_sent[0]);
  sb_free(&j.all);
  sb_free(&j.ink_calls);
  close(server);
  close(client);
  close(listener);
}

int main(void) {
  ie_net_init();
  check_buffered_and_plain_output();
  check_streamed_edit();
  puts("Inkling buffered and streamed tools preserve literal whitespace");
  return 0;
}
